from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from sqlalchemy import func, select

from app.db import get_session_factory
from app.jobs.scheduler import run_due
from app.models import JobRun, MonthlyReport, NotificationOutbox
from app.timeutil import CST, iso_cst, previous_month_period

ROOT = Path(__file__).resolve().parents[1]


def test_ac4_generation_at_second_day_nine(db):
    now = datetime(2026, 12, 2, 9, 0, tzinfo=CST)
    result = run_due(db, now)
    assert result["generation_due"] is True
    assert len(result["generated"]) == 1
    entry = result["generated"][0]
    assert entry["created"] is True
    assert entry["period"] == "2026-11"
    assert entry["status"] == "draft"

    report = db.scalar(select(MonthlyReport))
    assert report is not None
    assert (report.period_year, report.period_month) == (2026, 11)
    assert report.status == "draft"
    assert iso_cst(report.period_start) == "2026-11-01T00:00:00+08:00"
    assert iso_cst(report.period_end) == "2026-11-30T23:59:59+08:00"
    assert report.version == 1

    outbox = db.scalars(
        select(NotificationOutbox).where(
            NotificationOutbox.kind == "report_review_requested"
        )
    ).all()
    assert len(outbox) == 1
    assert outbox[0].recipient_id == "reviewer.one"
    assert outbox[0].payload["report_id"] == str(report.id)
    assert outbox[0].payload["period"] == "2026-11"


def test_ac4_second_tick_is_idempotent(db):
    now = datetime(2026, 12, 2, 9, 0, tzinfo=CST)
    run_due(db, now)
    again = run_due(db, datetime(2026, 12, 2, 11, 30, tzinfo=CST))
    assert again["generation_due"] is False
    assert again["generation_ran_before"] is True
    assert again["generated"] == []
    count = db.scalar(select(func.count()).select_from(MonthlyReport))
    assert count == 1
    ledger = db.get(JobRun, "generation:2026-11")
    assert ledger is not None
    assert ledger.kind == "generation"


def test_ac4_later_day_is_not_the_scheduled_moment(db):
    result = run_due(db, datetime(2026, 12, 3, 9, 0, tzinfo=CST))
    assert result["generation_due"] is False
    assert result["generated"] == []
    assert db.scalar(select(func.count()).select_from(MonthlyReport)) == 0


def test_ac4_force_reruns_after_ledger(db):
    run_due(db, datetime(2026, 12, 2, 9, 0, tzinfo=CST))
    forced = run_due(db, datetime(2026, 12, 8, 15, 0, tzinfo=CST), force=True)
    assert forced["generation_due"] is True
    assert forced["generated"][0]["created"] is False
    assert db.scalar(select(func.count()).select_from(MonthlyReport)) == 1


def test_ac4_before_nine_no_generation(db):
    result = run_due(db, datetime(2026, 12, 2, 8, 59, tzinfo=CST))
    assert result["generation_due"] is False
    assert result["generated"] == []
    assert db.scalar(select(func.count()).select_from(MonthlyReport)) == 0


def test_ac4_year_boundary_generates_december(db):
    result = run_due(db, datetime(2027, 1, 2, 9, 0, tzinfo=CST))
    assert result["generated"][0]["period"] == "2026-12"
    report = db.scalar(select(MonthlyReport))
    assert iso_cst(report.period_start) == "2026-12-01T00:00:00+08:00"
    assert iso_cst(report.period_end) == "2026-12-31T23:59:59+08:00"


def test_ac4_cli_accepts_injected_now(db):
    env = os.environ.copy()
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "app.jobs.monthly_report",
            "--now",
            "2027-02-02T09:00:00+08:00",
        ],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert completed.returncode == 0, completed.stderr
    result = json.loads(completed.stdout)
    assert result["generation_due"] is True
    assert result["generated"][0]["period"] == "2027-01"
    assert result["generated"][0]["created"] is True

    session = get_session_factory()()
    try:
        report = session.scalar(
            select(MonthlyReport).where(MonthlyReport.period_year == 2027)
        )
        assert report is not None
        assert report.status == "draft"
        assert iso_cst(report.period_end) == "2027-01-31T23:59:59+08:00"
    finally:
        session.close()


def test_ac4_period_end_is_last_second_of_previous_month():
    for now, expected in [
        (datetime(2026, 3, 2, 9, 0, tzinfo=CST), "2026-02-28T23:59:59+08:00"),
        (datetime(2028, 3, 2, 9, 0, tzinfo=CST), "2028-02-29T23:59:59+08:00"),
        (datetime(2026, 5, 2, 9, 0, tzinfo=CST), "2026-04-30T23:59:59+08:00"),
    ]:
        _start, end = previous_month_period(now)
        assert iso_cst(end) == expected
