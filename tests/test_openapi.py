from __future__ import annotations

import json

from app.scripts.export_openapi import main

EXPECTED_PATHS = {
    "/api/eval/monthly-reports",
    "/api/eval/monthly-reports/workbench",
    "/api/eval/monthly-reports/{report_id}",
    "/api/eval/monthly-reports/{report_id}/submit",
    "/api/eval/monthly-reports/{report_id}/approve",
    "/api/eval/monthly-reports/{report_id}/reject",
    "/api/eval/monthly-reports/{report_id}/publish",
    "/api/eval/monthly-reports/{report_id}/corrections",
    "/api/eval/monthly-reports/{report_id}/revisions",
    "/api/eval/monthly-reports/{report_id}/pdf",
}


def test_export_openapi_writes_all_paths(tmp_path):
    target = tmp_path / "openapi.json"
    assert main([str(target)]) == 0
    spec = json.loads(target.read_text(encoding="utf-8"))
    assert spec["openapi"].startswith("3.")
    assert EXPECTED_PATHS <= set(spec["paths"])
    patch_op = spec["paths"]["/api/eval/monthly-reports/{report_id}"]["patch"]
    assert "conclusion" in json.dumps(patch_op)
    assert spec["info"]["title"] == "Quality Monthly Report Lifecycle"
