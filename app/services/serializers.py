from __future__ import annotations

from ..models import MonthlyReport, ReportRevision
from ..schemas import (
    FailureModeOut,
    MetricRow,
    MetricsOut,
    ReportOut,
    RevisionOut,
    VersionRef,
)
from ..timeutil import iso_cst


def version_ref(report: MonthlyReport) -> VersionRef:
    return VersionRef(
        id=report.id,
        version=report.version,
        status=report.status,
        published_at=iso_cst(report.published_at),
        pdf_object_key=report.pdf_object_key,
        superseded_by_id=report.superseded_by_id,
    )


def report_to_out(report: MonthlyReport, family: list[MonthlyReport]) -> ReportOut:
    versions = sorted(family, key=lambda item: item.version)
    latest_version = max((item.version for item in versions), default=report.version)
    metrics = MetricsOut(
        rows=[MetricRow(**row) for row in report.metrics.get("rows", [])],
        total_cases=int(report.metrics.get("total_cases", 0)),
        data_revision=int(report.metrics.get("data_revision", 1)),
    )
    return ReportOut(
        id=report.id,
        org_id=report.org_id,
        site_id=report.site_id,
        family_id=report.family_id,
        version=report.version,
        period_year=report.period_year,
        period_month=report.period_month,
        period_start=iso_cst(report.period_start),
        period_end=iso_cst(report.period_end),
        status=report.status,
        conclusion=report.conclusion,
        next_month_improvements=report.next_month_improvements,
        failure_modes=[FailureModeOut(**mode) for mode in report.failure_modes],
        metrics=metrics,
        last_edited_by=report.last_edited_by,
        last_edited_at=iso_cst(report.last_edited_at),
        submitted_by=report.submitted_by,
        submitted_at=iso_cst(report.submitted_at),
        approved_by=report.approved_by,
        approved_at=iso_cst(report.approved_at),
        published_by=report.published_by,
        published_at=iso_cst(report.published_at),
        reject_reason=report.reject_reason,
        pdf_object_key=report.pdf_object_key,
        supersedes_id=report.supersedes_id,
        superseded_by_id=report.superseded_by_id,
        is_latest=report.version == latest_version,
        created_at=iso_cst(report.created_at),
        created_by=report.created_by,
        updated_at=iso_cst(report.updated_at),
        versions=[version_ref(item) for item in versions],
    )


def revision_to_out(revision: ReportRevision) -> RevisionOut:
    return RevisionOut(
        id=revision.id,
        report_id=revision.report_id,
        revision_no=revision.revision_no,
        editor_id=revision.editor_id,
        edited_at=iso_cst(revision.edited_at),
        change_note=revision.change_note,
        before=revision.before_payload,
        after=revision.after_payload,
    )
