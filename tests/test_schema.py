from __future__ import annotations

import os

from sqlalchemy import create_engine, inspect

from app.db import ensure_sqlite_directory


def test_migration_creates_the_four_tables():
    url = os.environ["DATABASE_URL"]
    ensure_sqlite_directory(url)
    engine = create_engine(url, future=True)
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert {
        "monthly_reports",
        "report_revisions",
        "notification_outbox",
        "job_runs",
    } <= tables
    columns = {column["name"] for column in inspector.get_columns("monthly_reports")}
    assert {
        "id",
        "org_id",
        "site_id",
        "family_id",
        "version",
        "period_year",
        "period_month",
        "period_start",
        "period_end",
        "status",
        "conclusion",
        "next_month_improvements",
        "failure_modes",
        "metrics",
        "created_at",
        "created_by",
        "updated_at",
        "deleted_at",
    } <= columns
    revision_columns = {
        column["name"] for column in inspector.get_columns("report_revisions")
    }
    assert {"report_id", "revision_no", "editor_id", "edited_at", "before_payload", "after_payload"} <= revision_columns
    indexes = {index["name"] for index in inspector.get_indexes("monthly_reports")}
    assert "ix_monthly_reports_org_period" in indexes
    engine.dispose()
