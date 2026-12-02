from __future__ import annotations

import json
import os
import sys

from sqlalchemy import create_engine, inspect

from ..db import ensure_sqlite_directory


def main(argv: list[str] | None = None) -> int:
    url = os.environ.get("DATABASE_URL", "sqlite+pysqlite:///./var/monthly_reports.db")
    ensure_sqlite_directory(url)
    engine = create_engine(url, future=True)
    inspector = inspect(engine)
    report: dict = {
        "backend": engine.url.get_backend_name(),
        "database": engine.url.database,
        "tables": {},
    }
    for table in sorted(inspector.get_table_names()):
        report["tables"][table] = {
            "columns": [
                {
                    "name": column["name"],
                    "type": str(column["type"]),
                    "nullable": column["nullable"],
                }
                for column in inspector.get_columns(table)
            ],
            "indexes": [index["name"] for index in inspector.get_indexes(table)],
            "unique_constraints": [
                constraint["name"]
                for constraint in inspector.get_unique_constraints(table)
            ],
        }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    engine.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(main())
