from __future__ import annotations

import os
from pathlib import Path

from app.services.pdf import build_report_pdf
from tests.helpers import make_report, publish_report


def test_publish_writes_pdf_and_workbench_exposes_it(client, db):
    report = make_report(db)
    body = publish_report(client, db, report.id)
    key = body["pdf_object_key"]
    assert key.endswith(".pdf")
    stored = Path(os.environ["REPORT_STORAGE_ROOT"]) / key
    assert stored.is_file()
    payload = stored.read_bytes()
    assert payload.startswith(b"%PDF")
    assert payload.rstrip().endswith(b"%%EOF")
    assert len(payload) > 2000

    download = client.get(
        f"/api/eval/monthly-reports/{report.id}/pdf", headers={"X-User-Id": "editor.one"}
    )
    assert download.status_code == 200
    assert download.headers["content-type"].startswith("application/pdf")
    assert download.content == payload

    workbench = client.get(
        "/api/eval/monthly-reports/workbench", headers={"X-User-Id": "editor.one"}
    ).json()
    assert workbench["total"] == 1
    assert workbench["items"][0]["id"] == str(report.id)


def test_pdf_is_not_written_before_publish(client, db):
    report = make_report(db)
    response = client.get(
        f"/api/eval/monthly-reports/{report.id}/pdf",
        headers={"X-User-Id": "editor.one"},
    )
    assert response.status_code == 404
    assert response.json()["code"] == "pdf_not_found"


def test_minimal_pdf_backend_also_produces_a_valid_file(db):
    report = make_report(db)
    payload = build_report_pdf(report, force_minimal=True)
    assert payload.startswith(b"%PDF-1.4")
    assert payload.rstrip().endswith(b"%%EOF")
    assert b"/Type /Page" in payload
    assert b"trailer" in payload
