from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..clock import now as clock_now
from ..config import get_settings
from ..models import MonthlyReport
from ..timeutil import as_utc, previous_month_period
from . import notifier
from .metrics_source import build_failure_modes, build_metrics


def previous_month_report(
    db: Session, org_id: uuid.UUID, year: int, month: int
) -> MonthlyReport | None:
    return db.scalar(
        select(MonthlyReport)
        .where(
            MonthlyReport.org_id == org_id,
            MonthlyReport.period_year == year,
            MonthlyReport.period_month == month,
            MonthlyReport.version == 1,
            MonthlyReport.deleted_at.is_(None),
        )
        .limit(1)
    )


def build_report(
    org_id: uuid.UUID,
    site_id: uuid.UUID,
    period_start: datetime,
    period_end: datetime,
    data_revision: int = 1,
    actor: str = "system:job",
) -> MonthlyReport:
    metrics = build_metrics(org_id, period_start, data_revision)
    failure_modes = build_failure_modes(org_id, period_start, metrics, data_revision)
    stamp = clock_now()
    report = MonthlyReport(
        org_id=org_id,
        site_id=site_id,
        family_id=uuid.uuid4(),
        version=1,
        period_year=period_start.year,
        period_month=period_start.month,
        period_start=as_utc(period_start),
        period_end=as_utc(period_end),
        status="generating",
        conclusion="",
        next_month_improvements="",
        failure_modes=failure_modes,
        metrics=metrics,
        last_edited_by=actor,
        last_edited_at=stamp,
        created_by=actor,
    )
    return report


def ensure_monthly_report(
    db: Session,
    org_id: uuid.UUID,
    site_id: uuid.UUID,
    now: datetime,
    actor: str = "system:job",
) -> tuple[MonthlyReport, bool]:
    period_start, period_end = previous_month_period(now)
    existing = previous_month_report(db, org_id, period_start.year, period_start.month)
    if existing is not None:
        return existing, False
    report = build_report(org_id, site_id, period_start, period_end, 1, actor)
    db.add(report)
    db.flush()
    report.status = "draft"
    notifier.notify_review_requested(db, report, get_settings().reviewer_ids)
    db.commit()
    return report, True
