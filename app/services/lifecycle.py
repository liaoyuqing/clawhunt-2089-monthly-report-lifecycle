from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..clock import now as clock_now
from ..errors import ApiError
from ..models import MonthlyReport
from ..timeutil import iso_cst, to_cst
from . import notifier
from .metrics_source import build_failure_modes, build_metrics
from .pdf import build_report_pdf
from .storage import get_storage

STATUSES = ("generating", "draft", "in_review", "approved", "published")

# Transition table. Every action names the only source status it accepts.
TRANSITIONS = {
    "submit": ("draft", "in_review"),
    "approve": ("in_review", "approved"),
    "reject": ("in_review", "draft"),
    "publish": ("approved", "published"),
}


def _require_status(report: MonthlyReport, action: str) -> None:
    expected, _target = TRANSITIONS[action]
    if report.status != expected:
        raise ApiError(
            409,
            "invalid_transition",
            f"Action {action!r} requires status {expected!r}; current status is {report.status!r}.",
            details={"action": action, "expected": expected, "current": report.status},
        )


def _stamp(report: MonthlyReport) -> None:
    report.updated_at = clock_now()


def submit(db: Session, report: MonthlyReport, user_id: str) -> MonthlyReport:
    _require_status(report, "submit")
    report.status = "in_review"
    report.submitted_by = user_id
    report.submitted_at = clock_now()
    _stamp(report)
    db.commit()
    return report


def approve(db: Session, report: MonthlyReport, user_id: str) -> MonthlyReport:
    _require_status(report, "approve")
    if report.last_edited_by == user_id:
        raise ApiError(
            403,
            "approver_is_last_editor",
            "The approver must not be the last editor of this report.",
            details={"last_edited_by": report.last_edited_by},
        )
    if report.submitted_by == user_id:
        raise ApiError(
            403,
            "approver_is_submitter",
            "The approver must not be the submitter of this report.",
            details={"submitted_by": report.submitted_by},
        )
    report.status = "approved"
    report.approved_by = user_id
    report.approved_at = clock_now()
    _stamp(report)
    db.commit()
    return report


def reject(db: Session, report: MonthlyReport, user_id: str, reason: str) -> MonthlyReport:
    _require_status(report, "reject")
    report.status = "draft"
    report.reject_reason = reason
    _stamp(report)
    notifier.notify_rejected(db, report, report.last_edited_by, reason)
    db.commit()
    return report


def publish(db: Session, report: MonthlyReport, user_id: str) -> MonthlyReport:
    _require_status(report, "publish")
    local = to_cst(report.period_start)
    key = (
        f"monthly-reports/{report.org_id}/{local.year}-{local.month:02d}/"
        f"v{report.version}/{report.id}.pdf"
    )
    pdf_bytes = build_report_pdf(report)
    get_storage().put(key, pdf_bytes)
    report.pdf_object_key = key
    report.status = "published"
    report.published_by = user_id
    report.published_at = clock_now()
    if report.supersedes_id is not None:
        previous = db.get(MonthlyReport, report.supersedes_id)
        if previous is not None:
            previous.superseded_by_id = report.id
    _stamp(report)
    db.commit()
    return report


def create_correction(
    db: Session, report: MonthlyReport, user_id: str, note: str | None = None
) -> MonthlyReport:
    if report.status != "published":
        raise ApiError(
            409,
            "correction_requires_published",
            "A correction version can only be created from a published report.",
        )
    family = db.scalars(
        select(MonthlyReport)
        .where(
            MonthlyReport.family_id == report.family_id,
            MonthlyReport.deleted_at.is_(None),
        )
        .order_by(MonthlyReport.version)
    ).all()
    latest = family[-1]
    if latest.version != report.version:
        raise ApiError(
            409,
            "correction_requires_latest",
            "Only the latest version of the report family can be corrected.",
        )
    open_versions = [item for item in family if item.status != "published"]
    if open_versions:
        raise ApiError(
            409,
            "correction_in_progress",
            "An unpublished correction already exists for this report family.",
        )
    new_version = report.version + 1
    period_start = report.period_start
    metrics = build_metrics(report.org_id, period_start, new_version)
    fresh_modes = build_failure_modes(report.org_id, period_start, metrics, new_version)
    by_code = {item["code"]: item for item in fresh_modes}
    failure_modes = []
    for previous_mode in report.failure_modes:
        merged = dict(by_code.get(previous_mode["code"], previous_mode))
        merged["name"] = previous_mode["name"]
        merged["description"] = previous_mode["description"]
        failure_modes.append(merged)
    stamp = clock_now()
    correction = MonthlyReport(
        org_id=report.org_id,
        site_id=report.site_id,
        family_id=report.family_id,
        version=new_version,
        period_year=report.period_year,
        period_month=report.period_month,
        period_start=report.period_start,
        period_end=report.period_end,
        status="draft",
        conclusion=report.conclusion,
        next_month_improvements=report.next_month_improvements,
        failure_modes=failure_modes,
        metrics=metrics,
        last_edited_by=user_id,
        last_edited_at=stamp,
        supersedes_id=report.id,
        created_by=user_id,
    )
    db.add(correction)
    db.flush()
    db.commit()
    return correction


def family_of(db: Session, report: MonthlyReport) -> list[MonthlyReport]:
    return list(
        db.scalars(
            select(MonthlyReport)
            .where(
                MonthlyReport.family_id == report.family_id,
                MonthlyReport.deleted_at.is_(None),
            )
            .order_by(MonthlyReport.version)
        ).all()
    )


def latest_published(db: Session, org_id: uuid.UUID, year: int, month: int) -> MonthlyReport | None:
    return db.scalar(
        select(MonthlyReport)
        .where(
            MonthlyReport.org_id == org_id,
            MonthlyReport.period_year == year,
            MonthlyReport.period_month == month,
            MonthlyReport.status == "published",
            MonthlyReport.deleted_at.is_(None),
        )
        .order_by(MonthlyReport.version.desc())
        .limit(1)
    )


def report_pdf_key(report: MonthlyReport) -> str:
    assert report.pdf_object_key
    return report.pdf_object_key


def published_label(report: MonthlyReport) -> str:
    return iso_cst(report.published_at) or ""
