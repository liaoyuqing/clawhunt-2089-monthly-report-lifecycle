from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import MonthlyReport
from ..services import lifecycle, notifier
from ..services.generation import ensure_monthly_report, previous_month_report
from ..services.tenants import active_tenants
from ..timeutil import fifth_business_day, iso_cst, previous_month_period, to_cst


def generation_is_due(local: datetime) -> bool:
    """The generation tick runs on day 2 from 09:00 local time."""
    return local.day == 2 and local.hour >= 9


def reminder_is_due(local: datetime) -> bool:
    """Reminders start on the 5th business day of the current month."""
    fifth = fifth_business_day(local.year, local.month)
    return local.date() > fifth or (local.date() == fifth and local.hour >= 9)


def run_generation(db: Session, now: datetime) -> list[dict]:
    local = to_cst(now)
    created_rows: list[dict] = []
    if not generation_is_due(local):
        return created_rows
    for tenant in active_tenants():
        report, created = ensure_monthly_report(
            db, tenant.org_id, tenant.site_id, local, actor="system:monthly-report-job"
        )
        created_rows.append(
            {
                "report_id": str(report.id),
                "period": f"{report.period_year}-{report.period_month:02d}",
                "status": report.status,
                "created": created,
            }
        )
    return created_rows


def run_reminders(db: Session, now: datetime) -> list[dict]:
    local = to_cst(now)
    sent: list[dict] = []
    if not reminder_is_due(local):
        return sent
    period_start, _period_end = previous_month_period(local)
    period_label = f"{period_start.year}-{period_start.month:02d}"
    day_label = local.date().isoformat()
    reviewers = get_settings().reviewer_ids
    for tenant in active_tenants():
        published = lifecycle.latest_published(
            db, tenant.org_id, period_start.year, period_start.month
        )
        if published is not None:
            continue
        report = previous_month_report(
            db, tenant.org_id, period_start.year, period_start.month
        )
        report_id = report.id if report is not None else None
        for reviewer in reviewers:
            if notifier.notify_overdue(
                db,
                tenant.org_id,
                period_label,
                report_id,
                reviewer,
                day_label,
            ):
                sent.append(
                    {
                        "recipient": reviewer,
                        "period": period_label,
                        "report_id": str(report_id) if report_id else None,
                        "business_day": day_label,
                    }
                )
    db.commit()
    return sent


def run_due(db: Session, now: datetime) -> dict:
    local = to_cst(now)
    result = {
        "now": iso_cst(local),
        "generation_due": generation_is_due(local),
        "reminder_due": reminder_is_due(local),
        "generated": run_generation(db, local),
        "reminders": run_reminders(db, local),
    }
    db.commit()
    return result


def pending_reports(db: Session, org_id) -> list[MonthlyReport]:
    return list(
        db.scalars(
            select(MonthlyReport).where(
                MonthlyReport.org_id == org_id,
                MonthlyReport.deleted_at.is_(None),
                MonthlyReport.status != "published",
            )
        ).all()
    )
