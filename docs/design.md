# 设计说明：质量月报生命周期

## 1. 数据模型

四张表，全部由 `alembic/versions/0001_monthly_reports.py` 建立：

- `monthly_reports`：一份月报的一个版本。业务字段含 `id(UUID)`、`org_id`、`site_id`、`family_id`、`version`、`period_year/month`、`period_start/end`、`status`、`conclusion`、`next_month_improvements`、`failure_modes(JSONB)`、`metrics(JSONB)`、编辑/提交/审批/发布审计列、`reject_reason`、`pdf_object_key`、`supersedes_id`、`superseded_by_id`，以及 `created_at/created_by/updated_at/deleted_at`。
- `report_revisions`：`report_id + revision_no` 唯一，保存编辑前后的三个可编辑字段快照与 `change_note`。
- `notification_outbox`：站内通知桩的待投递队列，`dedupe_key` 唯一。
- `job_runs`：定时任务账本，主键形如 `generation:2026-11`，记录 `kind/period/ran_at/detail`，使同一期间的生成 tick 只入账一次。

`family_id` 把同一期间的多个版本串起来；`(family_id, version)` 唯一，保证并发补正也不会生成重复版本号。

## 2. 时间与可注入时钟

- 所有时间以 UTC 入库，接口输出统一转成 `+08:00`（`iso_cst`）。
- 业务日历固定 `UTC+08:00`：中国标准时间无夏令时，且部分 Windows 主机没有 IANA 时区库，固定偏移避免部署差异。
- `app/clock.py` 用 `contextvars` 提供进程内可覆盖时钟；定时任务与 CLI 把 `now` 作为参数传入，测试不读真实系统日期。

## 3. 状态机与并发

状态转换集中在 `lifecycle.py`，接口层不直接改 `status`。每个动作在同一个事务里完成：校验当前状态 → 改状态与审计字段 → 提交。

并发重复提交由数据库唯一约束兜底：

- 生成：先查 `org + period + version=1`，再插入；唯一约束 `uq_monthly_reports_family_version` 保证不会出现两条 v1。
- 提醒：`notification_outbox.dedupe_key` 唯一，重复 tick 插入冲突即忽略。
- 修订号：`max(revision_no)+1` 加唯一约束 `uq_report_revisions_report_no`，并发编辑时后写者失败重试。

## 4. 数字不可变的实现

数据表格在生成时写入 `metrics`，编辑接口不暴露任何写入口：

1. 顶层字段做白名单，`metrics`、`rows`、`totals`、`numbers`、`period_*`、`status`、`version` 等直接 422 `data_table_readonly`；
2. 指标行自身的 key（如 `total_cases`）也按只读字段拦截，防止客户端把数字拍平到顶层；
3. 失败模式条目只接受 `code/name/description`，出现 `occurrences/count/share/value/percent` 即 422；
4. 修订记录的 before/after 只序列化三个可编辑字段，数字天然不在审计面内。

## 5. 版本与更正

发布版本不可变；更正不是修改 v1，而是创建同 `family_id` 的 v2：

- v2 的数据表按 `data_revision=2` 重新取数，名称/说明沿用 v1，结论与改进事项可继续编辑；
- v2 发布时把 v1 的 `superseded_by_id` 指向 v2；v1 仍是 `published`，可查询、可下载 PDF；
- 同族已有未发布版本时拒绝再建更正（409 `correction_in_progress`），避免版本分叉。

## 6. 定时判据

生成：2 日 09:00 的 tick 由 `generation_is_due(local, already_ran)` 判断，`already_ran` 来自 `job_runs` 账本（键 `generation:{yyyy-mm}`）。2 日 09:00 之后的第一次 tick 执行生成并记账，同一天的后续 tick（cron 重试、手工重跑）直接跳过；非 2 日不自动生成，运维补跑必须显式加 `--force`。数据层仍按 `org + period + version=1` 幂等，账本与查重互为兜底。

提醒：`today == 当月第 5 个工作日`，且当天 09:00 之后（其余日期不发）；第 5 个工作日由 `nth_business_day` 计算（跳过周末与可注入的节假日）。判据按「上月月报的最新版本是否 published」判断，避免 v2 草稿被误判为已发布。

## 7. 权限与数据范围

`get_principal` 是 S2-IAM 的替换点：从 `X-User-Id`、`X-Permissions`、`X-Org-Id` 构造主体。所有查询强制 `org_id == principal.org_id`，跨组织一律 404，不泄露存在性。

审批是四眼原则：`approve` 需要 `eval.report.approve`，且审批人不能等于 `last_edited_by`（内容最后编辑人），也不能等于 `submitted_by`（提交人）。状态迁移只写流程字段，不改 `last_edited_by`，避免把内容编辑者从审计面里洗掉。

## 8. 测试策略

- 时间注入：AC4 用显式 `now` 调用 `run_due`，并额外用子进程跑 CLI，证明确实由 `--now` 驱动；
- 状态覆盖：AC1 用「只读字段 / 指标 key / 失败模式计数」三类输入验证 422，并验证白名单字段可写；AC2 同时验证 403 与状态未被改变；AC3 验证 409、v2 创建、双版本查询、`latest_only` 与 PDF 键不同；
- 双数据库：SQLite（默认零依赖）与 PostgreSQL 16.16 各跑全量用例，迁移由 Alembic 在空库上执行；
- 反向对照：无权限、跨组织、非法转换、发布后 PATCH 均有失败用例，确保校验会变红。

