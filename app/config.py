from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    """Runtime settings. Every value comes from an environment variable."""

    database_url: str = "sqlite+pysqlite:///./var/monthly_reports.db"
    storage_root: str = "./var/storage"
    reviewer_ids: tuple[str, ...] = ("reviewer.one",)
    auto_create_schema: bool = False


def get_settings() -> Settings:
    return Settings(
        database_url=os.environ.get("DATABASE_URL", Settings.database_url),
        storage_root=os.environ.get("REPORT_STORAGE_ROOT", Settings.storage_root),
        reviewer_ids=tuple(
            item.strip()
            for item in os.environ.get("REPORT_REVIEWERS", "reviewer.one").split(",")
            if item.strip()
        ),
        auto_create_schema=os.environ.get("AUTO_CREATE_SCHEMA", "0") == "1",
    )
