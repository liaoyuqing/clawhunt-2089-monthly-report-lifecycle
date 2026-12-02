from __future__ import annotations

from app.services.tenants import DEMO_ORG_ID
from tests.helpers import APPROVE_PERMISSION, auth, make_report


def _to_in_review(client, report_id, editor="editor.one"):
    path = f"/api/eval/monthly-reports/{report_id}"
    response = client.patch(path, json={"conclusion": "已编辑"}, headers=auth(editor))
    assert response.status_code == 200, response.text
    response = client.post(path + "/submit", headers=auth(editor))
    assert response.status_code == 200, response.text
    return path


def test_ac2_last_editor_approve_returns_403(client, db):
    report = make_report(db)
    path = _to_in_review(client, report.id)
    response = client.post(
        path + "/approve",
        headers=auth("editor.one", APPROVE_PERMISSION),
    )
    assert response.status_code == 403, response.text
    assert response.json()["code"] == "approver_is_last_editor"
    current = client.get(path, headers=auth())
    assert current.json()["status"] == "in_review"


def test_ac2_different_approver_with_permission_succeeds(client, db):
    report = make_report(db)
    path = _to_in_review(client, report.id)
    response = client.post(
        path + "/approve",
        headers=auth("reviewer.two", APPROVE_PERMISSION),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "approved"
    assert body["approved_by"] == "reviewer.two"


def test_ac2_submitter_cannot_approve_own_submission(client, db):
    report = make_report(db)
    path = f"/api/eval/monthly-reports/{report.id}"
    edited = client.patch(path, json={"conclusion": "已编辑"}, headers=auth("editor.one"))
    assert edited.status_code == 200, edited.text
    submitted = client.post(path + "/submit", headers=auth("editor.two"))
    assert submitted.status_code == 200, submitted.text
    response = client.post(
        path + "/approve",
        headers=auth("editor.two", APPROVE_PERMISSION),
    )
    assert response.status_code == 403, response.text
    assert response.json()["code"] == "approver_is_submitter"


def test_ac2_approve_without_permission_returns_403(client, db):
    report = make_report(db)
    path = _to_in_review(client, report.id)
    response = client.post(path + "/approve", headers=auth("reviewer.two"))
    assert response.status_code == 403, response.text
    assert response.json()["code"] == "permission_denied"


def test_ac2_org_scope_hides_other_tenant_report(client, db):
    report = make_report(db)
    import uuid

    other = str(uuid.uuid4())
    response = client.get(
        f"/api/eval/monthly-reports/{report.id}",
        headers=auth(org=other),
    )
    assert response.status_code == 404
    listing = client.get("/api/eval/monthly-reports", headers=auth(org=other))
    assert listing.json()["total"] == 0
    assert str(DEMO_ORG_ID) != other
