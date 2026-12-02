from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from ..clock import now as clock_now
from ..db import get_db
from ..deps import PrincipalDep
from ..errors import ApiError
from ..models import MonthlyReport, ReportRevision
from ..schemas import ReportListOut, ReportOut, RevisionListOut
from ..services import lifecycle, revisions
from ..services.serializers import report_to_out, revision_to_out
from ..services.storage import get_storage

router = APIRouter(
    prefix="/api/eval/monthly-reports",
    tags=["monthly-reports"],
    responses={
        403: {"description": "Missing permission, or the approver is the last editor."},
        409: {"description": "Invalid state transition, published report is read-only, or correction conflict."},
        422: {"description": "Payload rejected: read-only data table number, unknown field, or missing required value."},
    },
)

ALLOWED_PATCH_FIELDS = {
    "conclusion",
    "next_month_improvements",
    "failure_modes",
    "change_note",
}
READONLY_FIELDS = {
    "metrics",
    "metric",
    "data",
    "table",
    "tables",
    "data_table",
    "data_tables",
    "rows",
    "numbers",
    "totals",
    "samples",
    "sample_counts",
    "period",
    "period_start",
    "period_end",
    "period_year",
    "period_month",
    "status",
    "version",
    "family_id",
    "org_id",
    "site_id",
    "pdf_object_key",
}
FAILURE_MODE_FIELDS = {"code", "name", "description"}
FAILURE_MODE_NUMERIC_FIELDS = {
    "occurrences",
    "count",
    "counts",
    "share",
    "share_pct",
    "value",
    "percent",
    "total",
}
EDITABLE_STATUSES = ("draft", "in_review")


def _load(db: Session, report_id: uuid.UUID, principal) -> MonthlyReport:
    report = db.get(MonthlyReport, report_id)
    if (
        report is None
        or report.deleted_at is not None
        or report.org_id != principal.org_id
    ):
        raise ApiError(404, "report_not_found", "Monthly report not found.")
    return report


def _out(db: Session, report: MonthlyReport) -> ReportOut:
    return report_to_out(report, lifecycle.family_of(db, report))


@router.get("", response_model=ReportListOut, summary="List monthly reports")
def list_reports(
    principal: PrincipalDep,
    db: Session = Depends(get_db),
    status: Annotated[str | None, Query(description="generating|draft|in_review|approved|published")] = None,
    period_year: Annotated[int | None, Query(ge=2000, le=2100)] = None,
    period_month: Annotated[int | None, Query(ge=1, le=12)] = None,
    version: Annotated[int | None, Query(ge=1)] = None,
    latest_only: Annotated[bool, Query(description="Return only the newest version of each report family")] = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ReportListOut:
    if status is not None and status not in lifecycle.STATUSES:
        raise ApiError(
            422,
            "invalid_status",
            f"Unknown status {status!r}; expected one of {', '.join(lifecycle.STATUSES)}.",
        )
    filters = [
        MonthlyReport.org_id == principal.org_id,
        MonthlyReport.deleted_at.is_(None),
    ]
    if status is not None:
        filters.append(MonthlyReport.status == status)
    if period_year is not None:
        filters.append(MonthlyReport.period_year == period_year)
    if period_month is not None:
        filters.append(MonthlyReport.period_month == period_month)
    if version is not None:
        filters.append(MonthlyReport.version == version)
    if latest_only:
        sibling = aliased(MonthlyReport)
        newest = (
            select(func.max(sibling.version))
            .where(
                sibling.family_id == MonthlyReport.family_id,
                sibling.deleted_at.is_(None),
            )
            .scalar_subquery()
        )
        filters.append(MonthlyReport.version == newest)
    total = db.scalar(select(func.count()).select_from(MonthlyReport).where(*filters)) or 0
    rows = db.scalars(
        select(MonthlyReport)
        .where(*filters)
        .order_by(
            MonthlyReport.period_year.desc(),
            MonthlyReport.period_month.desc(),
            MonthlyReport.version.desc(),
        )
        .limit(limit)
        .offset(offset)
    ).all()
    return ReportListOut(items=[_out(db, item) for item in rows], total=total)


@router.get(
    "/workbench",
    response_model=ReportListOut,
    summary="Published reports visible in the workbench column",
)
def workbench(
    principal: PrincipalDep,
    db: Session = Depends(get_db),
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ReportListOut:
    sibling = aliased(MonthlyReport)
    newest = (
        select(func.max(sibling.version))
        .where(
            sibling.family_id == MonthlyReport.family_id,
            sibling.deleted_at.is_(None),
        )
        .scalar_subquery()
    )
    filters = [
        MonthlyReport.org_id == principal.org_id,
        MonthlyReport.deleted_at.is_(None),
        MonthlyReport.status == "published",
        MonthlyReport.version == newest,
    ]
    total = db.scalar(select(func.count()).select_from(MonthlyReport).where(*filters)) or 0
    rows = db.scalars(
        select(MonthlyReport)
        .where(*filters)
        .order_by(MonthlyReport.period_year.desc(), MonthlyReport.period_month.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return ReportListOut(items=[_out(db, item) for item in rows], total=total)


@router.get("/{report_id}", response_model=ReportOut, summary="Read one report version")
def get_report(
    report_id: uuid.UUID, principal: PrincipalDep, db: Session = Depends(get_db)
) -> ReportOut:
    return _out(db, _load(db, report_id, principal))


def _validate_patch(payload: Any, report: MonthlyReport) -> dict:
    if not isinstance(payload, dict):
        raise ApiError(422, "invalid_payload", "PATCH body must be a JSON object.")
    metric_keys = {str(row.get("key", "")) for row in report.metrics.get("rows", [])}
    unknown = [key for key in payload if key not in ALLOWED_PATCH_FIELDS]
    readonly = [
        key
        for key in unknown
        if key.lower() in READONLY_FIELDS or key in metric_keys
    ]
    if readonly:
        raise ApiError(
            422,
            "data_table_readonly",
            "Data tables and their numbers are generated from the evaluation warehouse "
            "and cannot be edited; only conclusion, next month improvements and failure "
            "mode name/description are editable.",
            details={"readonly_fields": readonly},
        )
    if unknown:
        raise ApiError(
            422,
            "unknown_field",
            f"Unsupported field(s): {', '.join(unknown)}.",
            details={"unknown_fields": unknown},
        )
    return payload


def _validate_failure_modes(value: Any, current: list[dict]) -> list[dict]:
    if not isinstance(value, list):
        raise ApiError(422, "invalid_payload", "failure_modes must be a list.")
    codes = {mode["code"] for mode in current}
    seen: set[str] = set()
    updates: list[dict] = []
    for item in value:
        if not isinstance(item, dict):
            raise ApiError(422, "invalid_payload", "Each failure mode must be an object.")
        numeric = [key for key in item if key.lower() in FAILURE_MODE_NUMERIC_FIELDS]
        if numeric:
            raise ApiError(
                422,
                "data_table_readonly",
                "Failure mode occurrence counts and shares are part of the data table "
                "and cannot be edited.",
                details={"readonly_fields": numeric},
            )
        unknown = [key for key in item if key not in FAILURE_MODE_FIELDS]
        if unknown:
            raise ApiError(
                422,
                "unknown_field",
                f"Unsupported failure mode field(s): {', '.join(unknown)}.",
                details={"unknown_fields": unknown},
            )
        code = item.get("code")
        if not isinstance(code, str) or code not in codes:
            raise ApiError(
                422,
                "unknown_failure_mode",
                f"Unknown failure mode code {code!r}.",
            )
        if code in seen:
            raise ApiError(422, "duplicate_failure_mode", f"Duplicate failure mode {code!r}.")
        seen.add(code)
        update: dict[str, str] = {"code": code}
        if "name" in item:
            name = item["name"]
            if not isinstance(name, str) or not name.strip() or len(name) > 120:
                raise ApiError(422, "invalid_payload", "Failure mode name must be 1-120 characters.")
            update["name"] = name.strip()
        if "description" in item:
            description = item["description"]
            if not isinstance(description, str) or len(description) > 1000:
                raise ApiError(422, "invalid_payload", "Failure mode description must be a string of at most 1000 characters.")
            update["description"] = description.strip()
        if len(update) == 1:
            raise ApiError(422, "empty_patch", f"Failure mode {code!r} has no editable change.")
        updates.append(update)
    return updates


@router.patch("/{report_id}", response_model=ReportOut, summary="Edit conclusion, improvements and mode labels")
async def patch_report(
    report_id: uuid.UUID,
    request: Request,
    principal: PrincipalDep,
    db: Session = Depends(get_db),
) -> ReportOut:
    report = _load(db, report_id, principal)
    if report.status == "published":
        raise ApiError(
            409,
            "report_published_readonly",
            "A published report is read-only; publish a correction version instead.",
        )
    if report.status not in EDITABLE_STATUSES:
        raise ApiError(
            409,
            "report_not_editable",
            f"Status {report.status!r} does not allow editing.",
        )
    try:
        payload = await request.json()
    except Exception as exc:
        raise ApiError(422, "invalid_json", "PATCH body is not valid JSON.") from exc
    payload = _validate_patch(payload, report)
    before = revisions.snapshot(report)
    changed = False
    if "conclusion" in payload:
        value = payload["conclusion"]
        if not isinstance(value, str) or len(value) > 4000:
            raise ApiError(422, "invalid_payload", "conclusion must be a string of at most 4000 characters.")
        report.conclusion = value
        changed = True
    if "next_month_improvements" in payload:
        value = payload["next_month_improvements"]
        if not isinstance(value, str) or len(value) > 4000:
            raise ApiError(422, "invalid_payload", "next_month_improvements must be a string of at most 4000 characters.")
        report.next_month_improvements = value
        changed = True
    if "failure_modes" in payload:
        updates = _validate_failure_modes(payload["failure_modes"], report.failure_modes)
        merged = {mode["code"]: mode for mode in report.failure_modes}
        for update in updates:
            mode = merged[update["code"]]
            if "name" in update:
                mode["name"] = update["name"]
            if "description" in update:
                mode["description"] = update["description"]
        report.failure_modes = list(merged.values())
        changed = True
    change_note = payload.get("change_note")
    if change_note is not None and not isinstance(change_note, str):
        raise ApiError(422, "invalid_payload", "change_note must be a string.")
    if not changed:
        raise ApiError(422, "empty_patch", "PATCH does not contain any editable change.")
    report.last_edited_by = principal.user_id
    report.last_edited_at = clock_now()
    after = revisions.snapshot(report)
    revisions.record(db, report, before, after, principal.user_id, change_note)
    db.commit()
    return _out(db, report)


@router.post("/{report_id}/submit", response_model=ReportOut, summary="draft -> in_review")
def submit_report(
    report_id: uuid.UUID, principal: PrincipalDep, db: Session = Depends(get_db)
) -> ReportOut:
    report = _load(db, report_id, principal)
    lifecycle.submit(db, report, principal.user_id)
    return _out(db, report)


@router.post("/{report_id}/approve", response_model=ReportOut, summary="in_review -> approved")
def approve_report(
    report_id: uuid.UUID, principal: PrincipalDep, db: Session = Depends(get_db)
) -> ReportOut:
    principal.require("eval.report.approve")
    report = _load(db, report_id, principal)
    lifecycle.approve(db, report, principal.user_id)
    return _out(db, report)


@router.post("/{report_id}/reject", response_model=ReportOut, summary="in_review -> draft with a required reason")
async def reject_report(
    report_id: uuid.UUID,
    request: Request,
    principal: PrincipalDep,
    db: Session = Depends(get_db),
) -> ReportOut:
    report = _load(db, report_id, principal)
    try:
        payload = await request.json()
    except Exception as exc:
        raise ApiError(422, "invalid_json", "Reject body is not valid JSON.") from exc
    if not isinstance(payload, dict):
        raise ApiError(422, "invalid_payload", "Reject body must be a JSON object.")
    reason = payload.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        raise ApiError(422, "reject_reason_required", "A rejection reason is required.")
    lifecycle.reject(db, report, principal.user_id, reason.strip())
    return _out(db, report)


@router.post("/{report_id}/publish", response_model=ReportOut, summary="approved -> published, render and archive the PDF")
def publish_report(
    report_id: uuid.UUID, principal: PrincipalDep, db: Session = Depends(get_db)
) -> ReportOut:
    report = _load(db, report_id, principal)
    lifecycle.publish(db, report, principal.user_id)
    return _out(db, report)


@router.post(
    "/{report_id}/corrections",
    response_model=ReportOut,
    status_code=201,
    summary="Create the correction version v(n+1) of a published report",
)
async def create_correction(
    report_id: uuid.UUID,
    request: Request,
    principal: PrincipalDep,
    db: Session = Depends(get_db),
) -> ReportOut:
    report = _load(db, report_id, principal)
    note: str | None = None
    raw = await request.body()
    if raw:
        try:
            payload = await request.json()
        except Exception as exc:
            raise ApiError(422, "invalid_json", "Correction body is not valid JSON.") from exc
        if not isinstance(payload, dict):
            raise ApiError(422, "invalid_payload", "Correction body must be a JSON object.")
        note = payload.get("note")
        if note is not None and not isinstance(note, str):
            raise ApiError(422, "invalid_payload", "note must be a string.")
    correction = lifecycle.create_correction(db, report, principal.user_id, note)
    return _out(db, correction)


@router.get("/{report_id}/revisions", response_model=RevisionListOut, summary="Revision history of one report")
def list_revisions(
    report_id: uuid.UUID, principal: PrincipalDep, db: Session = Depends(get_db)
) -> RevisionListOut:
    report = _load(db, report_id, principal)
    rows = db.scalars(
        select(ReportRevision)
        .where(ReportRevision.report_id == report.id)
        .order_by(ReportRevision.revision_no)
    ).all()
    return RevisionListOut(
        items=[revision_to_out(item) for item in rows], total=len(rows)
    )


@router.get("/{report_id}/pdf", summary="Download the archived PDF")
def download_pdf(
    report_id: uuid.UUID, principal: PrincipalDep, db: Session = Depends(get_db)
) -> Response:
    report = _load(db, report_id, principal)
    if not report.pdf_object_key:
        raise ApiError(404, "pdf_not_found", "This report has not been published yet.")
    storage = get_storage()
    if not storage.exists(report.pdf_object_key):
        raise ApiError(404, "pdf_not_found", "The archived PDF is missing from object storage.")
    data = storage.read(report.pdf_object_key)
    filename = f"monthly-report-{report.period_year}-{report.period_month:02d}-v{report.version}.pdf"
    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )
