from __future__ import annotations

import copy

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import MonthlyReport, ReportRevision

TRACKED_FIELDS = ("conclusion", "next_month_improvements", "failure_modes")


def snapshot(report: MonthlyReport) -> dict:
    data = {field: copy.deepcopy(getattr(report, field)) for field in TRACKED_FIELDS}
    return data


def record(
    db: Session,
    report: MonthlyReport,
    before: dict,
    after: dict,
    editor_id: str,
    change_note: str | None,
) -> ReportRevision:
    current = db.scalar(
        select(func.max(ReportRevision.revision_no)).where(
            ReportRevision.report_id == report.id
        )
    )
    revision = ReportRevision(
        report_id=report.id,
        revision_no=(current or 0) + 1,
        editor_id=editor_id,
        edited_at=report.last_edited_at,
        change_note=change_note,
        before_payload=before,
        after_payload=after,
    )
    db.add(revision)
    db.flush()
    return revision
