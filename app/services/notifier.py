from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import NotificationOutbox

# In-app notification stub. It only writes an outbox row; nothing leaves the
# process. The platform notification service replaces ``enqueue`` and keeps the
# same payload contract.


def enqueue(
    db: Session,
    kind: str,
    recipient_id: str,
    report_id: uuid.UUID | None,
    payload: dict[str, Any],
    dedupe_key: str | None = None,
) -> NotificationOutbox | None:
    if dedupe_key:
        existing = db.scalar(
            select(NotificationOutbox).where(NotificationOutbox.dedupe_key == dedupe_key)
        )
        if existing is not None:
            return None
    row = NotificationOutbox(
        kind=kind,
        recipient_id=recipient_id,
        report_id=report_id,
        dedupe_key=dedupe_key,
        payload=payload,
    )
    db.add(row)
    db.flush()
    return row


def notify_review_requested(db: Session, report, reviewers: tuple[str, ...]) -> list[str]:
    sent: list[str] = []
    for reviewer in reviewers:
        row = enqueue(
            db,
            kind="report_review_requested",
            recipient_id=reviewer,
            report_id=report.id,
            payload={
                "report_id": str(report.id),
                "period": f"{report.period_year}-{report.period_month:02d}",
                "version": report.version,
                "status": report.status,
                "path": f"/api/eval/monthly-reports/{report.id}",
            },
            dedupe_key=f"review:{report.id}:{reviewer}",
        )
        if row is not None:
            sent.append(reviewer)
    return sent


def notify_rejected(db: Session, report, editor_id: str, reason: str) -> None:
    enqueue(
        db,
        kind="report_rejected",
        recipient_id=editor_id,
        report_id=report.id,
        payload={"report_id": str(report.id), "reason": reason},
        dedupe_key=f"rejected:{report.id}:{report.updated_at.isoformat()}",
    )


def notify_overdue(
    db: Session,
    org_id: uuid.UUID,
    period_label: str,
    report_id: uuid.UUID | None,
    recipient_id: str,
    day_label: str,
) -> bool:
    row = enqueue(
        db,
        kind="report_overdue",
        recipient_id=recipient_id,
        report_id=report_id,
        payload={
            "report_id": str(report_id) if report_id else None,
            "org_id": str(org_id),
            "period": period_label,
            "business_day": day_label,
            "message": "上月月报在第 5 个工作日仍未发布。",
        },
        dedupe_key=f"overdue:{org_id}:{period_label}:{day_label}",
    )
    return row is not None
