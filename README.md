# 质量月报定时生成、审阅编辑与发布

会员空间平台「评测、红队与质量月报」模块的月报生命周期服务。覆盖：

- 月报状态机：`generating → draft → in_review → approved → published`，驳回从 `in_review` 回到 `draft` 且原因必填；
- 定时生成：每月 2 日 09:00 生成上月 `draft`，数据截至上月最后一秒（`period_end` = 上月最后一天 23:59:59 +08:00），并写入站内通知桩提醒审阅人；
- 编辑约束：`PATCH` 只允许改「本月结论」「下月改进事项」与失败模式的名称/说明，数据表格与数字一律 422；
- 审批约束：`approve` 需要 `eval.report.approve`，且审批人不能是最后编辑人（403）；
- 修订记录：每次编辑落一条 `report_revisions`，可查某份月报的全部修订；
- 发布与更正：`publish` 生成最终 PDF 并归档到对象存储桩；已发布月报只读（PATCH 409），更正只能发 v2，v1/v2 均可查询；
- 逾期提醒：上月月报在当月第 5 个工作日仍未发布时写提醒（站内通知桩 + 定时检查）。

技术栈：Python 3.11+ / FastAPI / SQLAlchemy 2 / Alembic / PostgreSQL 16（同时支持 SQLite 零依赖运行）。

## 1. 目录结构

```text
app/
  main.py                  FastAPI 应用工厂，/healthz
  config.py                环境变量配置
  db.py                    引擎与会话（SQLite 自动建目录）
  timeutil.py              UTC+08:00 业务时间、上月区间、第 N 个工作日
  clock.py                 可注入时钟（contextvar）
  models.py                monthly_reports / report_revisions / notification_outbox / job_runs
  schemas.py               响应模型
  deps.py                  S2-IAM 桩（X-User-Id / X-Permissions / X-Org-Id）
  errors.py                统一错误体 {code, message, details?}
  api/reports.py           月报接口
  services/
    lifecycle.py           状态机、审批人校验、发布、更正版
    revisions.py           修订记录写入与快照
    generation.py          上月月报生成（幂等）
    metrics_source.py      评测数据源桩（确定性伪随机）
    notifier.py            站内通知桩（notification_outbox）
    storage.py             对象存储桩（本地目录）
    pdf.py                 最终 PDF（reportlab + 无依赖兜底实现）
    serializers.py         响应序列化
    tenants.py             组织目录桩
    calendar_stub.py       工作日日历桩
  jobs/
    monthly_report.py      每月 2 日 09:00 tick（生成 + 提醒）
    reminder.py            第 5 个工作日提醒 tick
    scheduler.py           到期判据与编排
  scripts/
    export_openapi.py      导出 docs/openapi.json
    schema_report.py       打印当前库的表/列/索引（迁移取证）
alembic/versions/0001_monthly_reports.py   四张表与索引的迁移
tests/                     pytest（40 个用例）
docs/openapi.json          OpenAPI 3.1 描述（脚本导出）
docs/checks/               真实运行日志（SQLite / PostgreSQL 16 / CLI / 版本）
```

## 2. 安装与运行

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

默认使用 SQLite（文件位于 `var/monthly_reports.db`，首次运行自动建目录，无需外部依赖）：

```bash
alembic upgrade head
uvicorn app.main:app --port 8080
```

服务只监听本机回环地址；生产由网关暴露。健康检查：`GET /healthz`。

### 2.1 PostgreSQL 16

数据库地址只从环境变量读取，口令不落盘：

```bash
export DATABASE_URL="postgresql+psycopg://postgres:<password>@<host>:<port>/<database>"
alembic upgrade head
uvicorn app.main:app --port 8080
```

`alembic/env.py` 优先读 `DATABASE_URL`，未设置时回退到 `alembic.ini` 的 `sqlalchemy.url`。

### 2.2 定时任务

任务入口支持 `--now` 注入当前时间（不依赖真实系统日期，便于取证与回放）：

```bash
# 每月 2 日 09:00：生成上月 draft + 通知审阅人
python -m app.jobs.monthly_report --now 2026-12-02T09:00:00+08:00
# 第 5 个工作日：检查上月月报是否仍未发布
python -m app.jobs.reminder --now 2026-12-07T09:30:00+08:00
```

生产调度器按下列规则挂载（时区必须是 UTC+08:00）：

```cron
0 9 2 * *   cd <project> && python -m app.jobs.monthly_report
30 9 * * *  cd <project> && python -m app.jobs.reminder
```

`monthly_report` 与 `reminder` 都是幂等 tick：同一个月重复执行不会生成第二份 v1；提醒只在第 5 个工作日当天写一次，按「组织 + 期间 + 日期」去重。

## 3. 状态机

`app/services/lifecycle.py` 的转换表是唯一事实源：

```python
STATUSES = ("generating", "draft", "in_review", "approved", "published")
TRANSITIONS = {
    "submit": ("draft", "in_review"),
    "approve": ("in_review", "approved"),
    "reject": ("in_review", "draft"),
    "publish": ("approved", "published"),
}
```

| 动作 | 允许的源状态 | 目标状态 | 额外守卫 |
| --- | --- | --- | --- |
| 生成 | - | generating → draft | 同一组织同一期间只建 v1；生成后写通知 |
| submit | draft | in_review | 记录 `submitted_by/at` |
| approve | in_review | approved | 需 `eval.report.approve`；审批人 ≠ 最后编辑人 |
| reject | in_review | draft | `reason` 必填（422），写 `reject_reason` |
| publish | approved | published | 生成 PDF、写对象存储、置 `published_by/at` |
| corrections | published | 新版本 draft | 只能针对最新已发布版本；同族已有未发布更正则 409 |

非法转换统一 409 `invalid_transition`，错误体带 `expected/current`。

## 4. 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/eval/monthly-reports` | 列表；`status`、`period_year`、`period_month`、`version`、`latest_only`、`limit`、`offset` |
| GET | `/api/eval/monthly-reports/workbench` | 工作台「质量月报」栏目：每个家族的最新已发布版本 |
| GET | `/api/eval/monthly-reports/{id}` | 单个版本；响应内 `versions[]` 带同族全部版本 |
| PATCH | `/api/eval/monthly-reports/{id}` | 白名单编辑；已发布 409；数据表格 422 |
| POST | `/api/eval/monthly-reports/{id}/submit` | draft → in_review |
| POST | `/api/eval/monthly-reports/{id}/approve` | in_review → approved |
| POST | `/api/eval/monthly-reports/{id}/reject` | in_review → draft，`reason` 必填 |
| POST | `/api/eval/monthly-reports/{id}/publish` | approved → published，生成并归档 PDF |
| POST | `/api/eval/monthly-reports/{id}/corrections` | 基于已发布版本创建 v(n+1) draft |
| GET | `/api/eval/monthly-reports/{id}/revisions` | 该版本全部修订记录（按 `revision_no` 升序） |
| GET | `/api/eval/monthly-reports/{id}/pdf` | 下载归档 PDF |

列表与详情按 `X-Org-Id` 做数据范围过滤（S2-IAM 桩），跨组织返回 404 / 空列表。

### 4.1 PATCH 白名单与 422

允许字段：`conclusion`、`next_month_improvements`、`failure_modes`（每项仅 `code`、`name`、`description`）、`change_note`。

```python
metric_keys = {str(row.get("key", "")) for row in report.metrics.get("rows", [])}
unknown = [key for key in payload if key not in ALLOWED_PATCH_FIELDS]
readonly = [
    key
    for key in unknown
    if key.lower() in READONLY_FIELDS or key in metric_keys
]
if readonly:
    raise ApiError(422, "data_table_readonly", ...)
```

`READONLY_FIELDS` 覆盖 `metrics / data / rows / totals / numbers / period_* / status / version` 等；失败模式条目里出现 `occurrences / count / share / value / percent` 同样 422 `data_table_readonly`。未知字段 422 `unknown_field`，空补丁 422 `empty_patch`。

### 4.2 审批人校验

```python
def approve(db, report, user_id):
    _require_status(report, "approve")
    if report.last_edited_by == user_id:
        raise ApiError(403, "approver_is_last_editor", ...)
    if report.submitted_by == user_id:
        raise ApiError(403, "approver_is_submitter", ...)
    report.status = "approved"
    report.approved_by = user_id
    report.approved_at = clock_now()
```

权限在接口层先校验：`principal.require("eval.report.approve")`，缺失返回 403 `permission_denied`。

状态迁移只写 `submitted_by / approved_by / published_by / reject_reason` 等流程字段，不覆盖 `last_edited_by`；因此「编辑 → 提交 → 审批」链路上，内容编辑者与提交人都不能成为审批人：审批人等于 `last_edited_by` 返回 403 `approver_is_last_editor`，等于 `submitted_by` 返回 403 `approver_is_submitter`。

### 4.3 修订记录

每次 PATCH 成功写一条 `report_revisions`：`revision_no` 自增、`editor_id`、`edited_at`、`change_note`、`before_payload`、`after_payload`（只含三个可编辑字段的快照，数字不在内）。驳回、提交、审批、发布不改这三个字段，因此不写修订。

```python
current = db.scalar(select(func.max(ReportRevision.revision_no)).where(
    ReportRevision.report_id == report.id))
revision = ReportRevision(
    report_id=report.id,
    revision_no=(current or 0) + 1,
    editor_id=editor_id,
    edited_at=report.last_edited_at,
    change_note=change_note,
    before_payload=before,
    after_payload=after,
)
```

### 4.4 发布、PDF 与对象存储

`publish` 以 `monthly-reports/{org}/{yyyy-mm}/v{n}/{report_id}.pdf` 为对象键写入存储桩（`REPORT_STORAGE_ROOT`，默认 `var/storage`），并把键写回 `pdf_object_key`。PDF 由 `app/services/pdf.py` 生成：优先 `reportlab` + `STSong-Light` CID 字体（中文可读），无该依赖时回退到自带的 PDF 1.4 写入器（内置 Helvetica，仅拉丁字符，数字与结构完整）。发布**不**触发任何邮件或站外消息。

### 4.5 更正版 v2

已发布版本 PATCH 返回 409 `report_published_readonly`。更正流程：

1. `POST /{id}/corrections` 基于 v1 创建 v2（同 `family_id`，`version=2`，`supersedes_id=v1.id`，状态 `draft`）；数据表按 `data_revision=2` 重新取数，失败模式的名称/说明沿用 v1；
2. v2 走 submit/approve/publish；发布时回写 v1 的 `superseded_by_id`；
3. v1 与 v2 都可 `GET`，列表中同时出现；`latest_only=true` 或 `/workbench` 只返回 v2。

## 5. 定时生成与逾期提醒

- 生成判据：`generation_is_due(local, already_ran)` 即 `not already_ran and local.day == 2 and local.hour >= 9`（`app/jobs/scheduler.py`）。`already_ran` 读自 `job_runs` 账本（键 `generation:{yyyy-mm}`）：2 日 09:00 后的第一次 tick 执行生成，后续 tick 直接跳过；非 2 日不自动生成，漏跑时用 `--force` 显式补跑。
- 数据截止：`previous_month_period()` 取当月 1 日 00:00（+08:00）减 1 秒，再回到该月 1 日 00:00。因此 2026-12-02 生成的是 2026-11，`period_end = 2026-11-30T23:59:59+08:00`。
- 幂等：两层。调度层用 `job_runs` 账本记录本期已执行；数据层按 `org + period_year + period_month + version=1` 查重，已有则 `created=false`。
- 通知桩：写 `notification_outbox(kind=report_review_requested)`，收件人来自 `REPORT_REVIEWERS`（逗号分隔，默认 `reviewer.one`），同一报告同一审阅人只写一次。
- 提醒判据：仅在当月第 5 个工作日（跳过周末与 `HOLIDAYS` 桩）09:00 之后，若上月月报的最新版本不是 `published`，按「组织 + 期间 + 日期」写 `report_overdue`；该日重复 tick 不重复写，其余日期不发。

全部时间参数都显式传入 `run_due(db, now)` / `run_reminders(db, now)`，测试与 CLI 均不读取真实系统日期。

## 6. 错误码

所有错误体统一为 `{"code": "...", "message": "...", "details": {...}}`。

| HTTP | code | 场景 |
| --- | --- | --- |
| 401 | `unauthenticated` | 缺少 `X-User-Id` |
| 403 | `permission_denied` | 缺少 `eval.report.approve` |
| 403 | `approver_is_last_editor` | 审批人 = 最后编辑人 |
| 403 | `approver_is_submitter` | 审批人 = 该版本提交人 |
| 404 | `report_not_found` | 不存在、已软删或跨组织 |
| 404 | `pdf_not_found` | 未发布或归档文件缺失 |
| 409 | `report_published_readonly` | 已发布月报 PATCH |
| 409 | `report_not_editable` | `generating/approved` 状态 PATCH |
| 409 | `invalid_transition` | 动作与当前状态不符 |
| 409 | `correction_requires_published` | 非发布版本发起更正 |
| 409 | `correction_requires_latest` | 对旧版本发起更正 |
| 409 | `correction_in_progress` | 同族已有未发布更正 |
| 422 | `data_table_readonly` | 试图修改数据表格/数字 |
| 422 | `unknown_field` | 白名单之外的字段 |
| 422 | `empty_patch` | 没有任何可编辑变更 |
| 422 | `reject_reason_required` | 驳回未给原因 |
| 422 | `invalid_status` / `invalid_payload` / `invalid_json` | 参数不合法 |

## 7. 桩与对接点

| 依赖 | 本仓库实现 | 生产对接 |
| --- | --- | --- |
| S2-IAM 身份/角色/数据范围 | `app/deps.py`：`X-User-Id`、`X-Permissions`（逗号分隔）、`X-Org-Id` | 替换 `get_principal` 为 IAM token 校验；权限点名称保持 `eval.report.approve` |
| 站内通知 | `notification_outbox` 表 + `notifier.enqueue` | 换成平台通知服务投递，payload 契约不变 |
| 对象存储 | `LocalObjectStorage`（本地目录） | 换成对象存储客户端，仅依赖 `put/read/exists` |
| 评测数据源 | `metrics_source.py` 的确定性伪随机 | 接评测仓库按 `org + 期间 + data_revision` 取数 |
| 工作日日历 | `calendar_stub.HOLIDAYS` | 接企业日历，注入法定节假日 |
| 组织目录 | `tenants.active_tenants()`，可用 `REPORT_TENANTS=org:site,...` 覆盖 | 接 IAM 组织列表 |

## 8. 测试

40 个用例，SQLite 与 PostgreSQL 16 各跑一遍；日志在 `docs/checks/`。

```bash
# SQLite（默认，零外部依赖）
python -m pytest -v

# PostgreSQL 16
export TEST_DATABASE_URL="postgresql+psycopg://postgres:<password>@<host>:<port>/<database>"
alembic upgrade head
python -m pytest -v
```

| AC | 用例 | 断言要点 |
| --- | --- | --- |
| AC1 PATCH 数字 422 | `tests/test_ac1_patch_returns_422.py` | `metrics`/`total_cases`/失败模式 `occurrences` 均 422 `data_table_readonly`；结论与名称/说明可改且数字不变 |
| AC2 最后编辑人 approve 403 | `tests/test_ac2_approver_returns_403.py` | 403 `approver_is_last_editor`，状态仍 `in_review`；换人且有权限则 200；无权限 403 |
| AC3 发布后 PATCH 409，v1/v2 可查 | `tests/test_ac3_published_and_correction.py` | 409 `report_published_readonly`；更正版 v2 `data_revision=2`；v1/v2 均 200，`superseded_by_id` 回写，`latest_only` 只留 v2 |
| AC4 冻结时间 2 日 09:00 生成上月 draft | `tests/test_ac4_scheduled_generation.py` | `run_due(2026-12-02T09:00+08:00)` 生成 2026-11 `draft`，`period_end=2026-11-30T23:59:59+08:00`；08:59 不生成；11:30 的第二次 tick 因 `job_runs` 账本不再生成（`generation_due=false`）；非 2 日不生成；`--force` 显式补跑；跨年与 2 月闰年边界；CLI `--now` 子进程实跑 |

另有：生命周期与错误体（`test_lifecycle.py`）、修订记录（`test_revisions.py`）、第 5 个工作日提醒（`test_reminders.py`）、PDF 与存储（`test_pdf_and_storage.py`）、OpenAPI 导出（`test_openapi.py`）、迁移建表（`test_schema.py`）。

## 9. 证据目录

| 文件 | 内容 |
| --- | --- |
| `docs/checks/sqlite-pytest.log` | SQLite 全量用例，`40 passed` |
| `docs/checks/postgres16-pytest.log` | PostgreSQL 16.16 全量用例，`40 passed` |
| `docs/checks/sqlite-alembic.log` / `postgres16-alembic.log` | 迁移从空库到 head 的真实输出 |
| `docs/checks/sqlite-schema.log` / `postgres16-schema.log` | 迁移后的表、列、索引 |
| `docs/checks/ac4-job-cli.log` | 定时任务 CLI 在注入时间下的四次真实输出（09:00 生成、11:30 跳过、12-07 提醒、12-08 --force 补跑） |
| `docs/checks/versions.log` | 运行时与依赖版本 |
| `docs/checks/openapi-export.log` | OpenAPI 导出结果（11 条路径） |

## 10. 已知边界

- 定时器本身不自带守护进程：仓库提供幂等 tick 入口，由外部 cron / 调度平台按 +08:00 触发；漏跑时用 `--force` 显式补跑，不会在非 2 日静默生成。
- 通知与对象存储均为桩：只落库/落本地目录，不向站外发送，也不依赖云账号。
- PDF 使用 CID 字体引用（不嵌入字形）；部分阅读器会用替代字体显示中文。无 `reportlab` 时回退到内置拉丁字体，中文结论不进入 PDF 正文（接口与数据库中的中文不受影响）。
- 评测数据源是确定性伪随机桩，数字仅用于演示流程；生产按 `metrics_source` 的对接说明替换。
- 软删除字段已建好，但本单未提供删除接口；列表与详情默认过滤 `deleted_at`。
- 工作日日历只排除周末；法定节假日通过 `calendar_stub.HOLIDAYS` 注入。

## 11. 数据与保密

所有组织、站点、评测样本、失败模式与人员标识均为虚构；仓库不含客户名称、真实个人信息、平台密钥或中间件口令。配置只从环境变量读取，示例统一写 `<password>` / `<host>`。

