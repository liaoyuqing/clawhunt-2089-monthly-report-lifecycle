from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import func, select

from app.jobs.scheduler import run_due, run_reminders
from app.models import NotificationOutbox
from app.timeutil import CST, fifth_business_day
from tests.helpers import auth, make_report, publish_report


def test_fifth_business_day_of_december_2026_is_the_7th():
    assert fifth_business_day(2026, 12) == date(2026, 12, 7)


def test_no_reminder_before_fifth_business_day(db):
    run_due(db, datetime(2026, 12, 2, 9, 0, tzinfo=CST))
    early = run_reminders(db, datetime(2026, 12, 4, 10, 0, tzinfo=CST))
    assert early == []
    assert (
        db.scalar(
            select(func.count())
            .select_from(NotificationOutbox)
            .where(NotificationOutbox.kind == "report_overdue")
        )
        == 0
    )


def test_reminder_on_fifth_business_day_when_unpublished(db):
    run_due(db, datetime(2026, 12, 2, 9, 0, tzinfo=CST))
    sent = run_reminders(db, datetime(2026, 12, 7, 9, 30, tzinfo=CST))
    assert len(sent) == 1
    assert sent[0]["recipient"] == "reviewer.one"
    assert sent[0]["period"] == "2026-11"
    again = run_reminders(db, datetime(2026, 12, 7, 15, 0, tzinfo=CST))
    assert again == []


def test_no_reminder_when_previous_month_is_published(client, db):
    report = make_report(db)
    publish_report(client, db, report.id)
    sent = run_reminders(db, datetime(2026, 12, 7, 10, 0, tzinfo=CST))
    assert sent == []

def test_no_reminder_after_the_fifth_business_day(db):
    run_due(db, datetime(2026, 12, 2, 9, 0, tzinfo=CST))
    late = run_reminders(db, datetime(2026, 12, 8, 9, 30, tzinfo=CST))
    assert late == []
    assert (
        db.scalar(
            select(func.count())
            .select_from(NotificationOutbox)
            .where(NotificationOutbox.kind == "report_overdue")
        )
        == 0
    )
