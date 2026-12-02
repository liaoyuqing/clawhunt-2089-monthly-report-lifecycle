from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import JobRun, MonthlyReport
from ..services import lifecycle, notifier
from ..services.generation import ensure_monthly_report, previous_month_report
from ..services.tenants import active_tenants
from ..timeutil import fifth_business_day, iso_cst, previous_month_period, to_cst


def generation_key(local: datetime) -> tuple[str, str]:
    period_start, _period_end = previous_month_period(local)
    label = f"{period_start.year}-{period_start.month:02d}"
    return f"generation:{label}", label


def generation_is_due(local: datetime, already_ran: bool = False) -> bool:
    """The generation tick belongs to 09:00 on day 2, and runs only once.

    ``already_ran`` comes from the ``job_runs`` ledger, so a second tick on the
    same day (cron retries, manual reruns) never re-enters the generation path.
    Later days are not the scheduled moment; recovery uses the explicit
    ``--force`` flag of the job entry point.
    """
    return not already_ran and local.day == 2 and local.hour >= 9


def reminder_is_due(local: datetime) -> bool:
    """Reminders start on the 5th business day of the current month."""
    fifth = fifth_business_day(local.year, local.month)
    return local.date() > fifth or (local.date() == fifth and local.hour >= 9)


def run_generation(db: Session, now: datetime, force: bool = False) -> list[dict]:
    local = to_cst(now)
    key, label = generation_key(local)
    ledger = db.get(JobRun, key)
    if not force and not generation_is_due(local, ledger is not None):
        return []
    created_rows: list[dict] = []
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
    if ledger is not None:
        ledger.ran_at = local
        ledger.detail = {"reports": len(created_rows), "forced": True}
    else:
        db.add(
            JobRun(
                key=key,
                kind="generation",
                period=label,
                ran_at=local,
                detail={"reports": len(created_rows)},
            )
        )
    db.commit()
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


def run_due(db: Session, now: datetime, force: bool = False) -> dict:
    local = to_cst(now)
    key, _label = generation_key(local)
    already_ran = db.get(JobRun, key) is not None
    due = force or generation_is_due(local, already_ran)
    result = {
        "now": iso_cst(local),
        "generation_due": due,
        "generation_ran_before": already_ran,
        "reminder_due": reminder_is_due(local),
        "generated": run_generation(db, local, force=force) if due else [],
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
