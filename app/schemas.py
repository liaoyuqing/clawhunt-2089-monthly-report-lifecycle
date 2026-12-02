from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class VersionRef(BaseModel):
    id: uuid.UUID
    version: int
    status: str
    published_at: str | None = None
    pdf_object_key: str | None = None
    superseded_by_id: uuid.UUID | None = None


class FailureModeOut(BaseModel):
    code: str
    name: str
    description: str
    occurrences: int
    share_pct: float


class MetricRow(BaseModel):
    key: str
    label: str
    value: int | float
    unit: str | None = None


class MetricsOut(BaseModel):
    rows: list[MetricRow] = Field(default_factory=list)
    total_cases: int = 0
    data_revision: int = 1


class ReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    org_id: uuid.UUID
    site_id: uuid.UUID
    family_id: uuid.UUID
    version: int
    period_year: int
    period_month: int
    period_start: str
    period_end: str
    status: str
    conclusion: str
    next_month_improvements: str
    failure_modes: list[FailureModeOut]
    metrics: MetricsOut
    last_edited_by: str
    last_edited_at: str
    submitted_by: str | None
    submitted_at: str | None
    approved_by: str | None
    approved_at: str | None
    published_by: str | None
    published_at: str | None
    reject_reason: str | None
    pdf_object_key: str | None
    supersedes_id: uuid.UUID | None
    superseded_by_id: uuid.UUID | None
    is_latest: bool
    created_at: str
    created_by: str
    updated_at: str
    versions: list[VersionRef] = Field(default_factory=list)


class ReportListOut(BaseModel):
    items: list[ReportOut]
    total: int


class RevisionOut(BaseModel):
    id: uuid.UUID
    report_id: uuid.UUID
    revision_no: int
    editor_id: str
    edited_at: str
    change_note: str | None
    before: dict[str, Any]
    after: dict[str, Any]


class RevisionListOut(BaseModel):
    items: list[RevisionOut]
    total: int


class ActionOut(BaseModel):
    id: uuid.UUID
    status: str
    version: int
    updated_at: str
    detail: str | None = None


class HealthOut(BaseModel):
    status: str
    service: str
    time: str
