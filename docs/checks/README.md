# 运行证据

本目录是仓库内真实命令的输出，未做人工改写（路径与口令已脱敏）。

| 文件 | 生成命令 | 结论 |
| --- | --- | --- |
| `sqlite-pytest.log` | `python -m pytest -v` | 40 passed |
| `postgres16-pytest.log` | `TEST_DATABASE_URL=postgresql+psycopg://postgres:<password>@<host>:<port>/<database> python -m pytest -v` | 40 passed |
| `sqlite-alembic.log` | `python -m alembic upgrade head`（空库） | 0001 升级成功 |
| `postgres16-alembic.log` | 同上，PostgreSQL 16.16 | 0001 升级成功 |
| `sqlite-schema.log` / `postgres16-schema.log` | `python -m app.scripts.schema_report` | 四张业务表 + 索引 |
| `ac4-job-cli.log` | `python -m app.jobs.monthly_report --now ...` 四次 | 12-02 09:00 生成 2026-11 draft；11:30 跳过；12-07 触发逾期提醒；12-08 `--force` 补跑不重复建单 |
| `versions.log` | `python -c ...` | 运行时与依赖版本 |
| `openapi-export.log` | `python -m app.scripts.export_openapi` | 11 条路径 |

PostgreSQL 实例为 16.16（`select version()` 输出见日志首行），库名 `ch2089_ci`，测试后已清理。

