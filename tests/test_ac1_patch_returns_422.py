from __future__ import annotations

from tests.helpers import auth, make_report


def test_ac1_patch_numeric_table_returns_422(client, db):
    report = make_report(db)
    response = client.patch(
        f"/api/eval/monthly-reports/{report.id}",
        json={"metrics": {"rows": [{"key": "total_cases", "value": 1}]}},
        headers=auth(),
    )
    assert response.status_code == 422, response.text
    body = response.json()
    assert body["code"] == "data_table_readonly"
    assert "metrics" in body["details"]["readonly_fields"]


def test_ac1_patch_single_number_returns_422(client, db):
    report = make_report(db)
    response = client.patch(
        f"/api/eval/monthly-reports/{report.id}",
        json={"total_cases": 42},
        headers=auth(),
    )
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "data_table_readonly"


def test_ac1_patch_failure_mode_occurrences_returns_422(client, db):
    report = make_report(db)
    code = report.failure_modes[0]["code"]
    response = client.patch(
        f"/api/eval/monthly-reports/{report.id}",
        json={"failure_modes": [{"code": code, "name": "改名", "occurrences": 0}]},
        headers=auth(),
    )
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "data_table_readonly"


def test_ac1_editable_fields_are_accepted(client, db):
    report = make_report(db)
    before_metrics = report.metrics
    before_modes = report.failure_modes
    code = before_modes[0]["code"]
    response = client.patch(
        f"/api/eval/monthly-reports/{report.id}",
        json={
            "conclusion": "本月整体稳定。",
            "next_month_improvements": "补充检索召回。",
            "failure_modes": [{"code": code, "name": "检索召回不足", "description": "需要扩充语料。"}],
            "change_note": "首次填写结论",
        },
        headers=auth(),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["conclusion"] == "本月整体稳定。"
    assert body["metrics"] == before_metrics
    assert body["failure_modes"][0]["name"] == "检索召回不足"
    assert body["failure_modes"][0]["occurrences"] == before_modes[0]["occurrences"]
    assert body["last_edited_by"] == "editor.one"


def test_ac1_unknown_field_returns_422(client, db):
    report = make_report(db)
    response = client.patch(
        f"/api/eval/monthly-reports/{report.id}",
        json={"conclusions": "typo"},
        headers=auth(),
    )
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "unknown_field"
