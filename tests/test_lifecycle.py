from __future__ import annotations

from tests.helpers import APPROVE_PERMISSION, auth, make_report, publish_report


def test_reject_requires_reason(client, db):
    report = make_report(db)
    path = f"/api/eval/monthly-reports/{report.id}"
    assert client.patch(path, json={"conclusion": "初稿"}, headers=auth()).status_code == 200
    assert client.post(path + "/submit", headers=auth()).status_code == 200
    response = client.post(path + "/reject", json={}, headers=auth("reviewer.two"))
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "reject_reason_required"


def test_reject_moves_in_review_back_to_draft(client, db):
    report = make_report(db)
    path = f"/api/eval/monthly-reports/{report.id}"
    client.patch(path, json={"conclusion": "初稿"}, headers=auth())
    client.post(path + "/submit", headers=auth())
    response = client.post(
        path + "/reject",
        json={"reason": "失败模式说明不充分"},
        headers=auth("reviewer.two", APPROVE_PERMISSION),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "draft"
    assert body["reject_reason"] == "失败模式说明不充分"
    assert body["submitted_by"] == "editor.one"
    revised = client.patch(
        path,
        json={"next_month_improvements": "补充说明后重新提交"},
        headers=auth(),
    )
    assert revised.status_code == 200
    assert client.post(path + "/submit", headers=auth()).status_code == 200


def test_publish_requires_approved_status(client, db):
    report = make_report(db)
    path = f"/api/eval/monthly-reports/{report.id}"
    response = client.post(path + "/publish", headers=auth())
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "invalid_transition"


def test_submit_requires_draft_status(client, db):
    report = make_report(db)
    path = f"/api/eval/monthly-reports/{report.id}"
    client.patch(path, json={"conclusion": "x"}, headers=auth())
    client.post(path + "/submit", headers=auth())
    response = client.post(path + "/submit", headers=auth())
    assert response.status_code == 409
    assert response.json()["code"] == "invalid_transition"


def test_error_bodies_are_uniform(client, db):
    report = make_report(db)
    path = f"/api/eval/monthly-reports/{report.id}"
    for response in (
        client.patch(path, json={"metrics": {}}, headers=auth()),
        client.post(path + "/publish", headers=auth()),
    ):
        body = response.json()
        assert isinstance(body.get("code"), str)
        assert isinstance(body.get("message"), str)
    missing = client.get(path)
    assert missing.status_code == 401
    assert missing.json()["code"] == "unauthenticated"


def test_list_filters_by_status_and_month(client, db):
    first = make_report(db, now=datetime_now(2026, 12))
    second = make_report(db, now=datetime_now(2027, 1))
    third = make_report(db, now=datetime_now(2027, 2))
    publish_report(client, db, third.id, period="2027-01")
    listed = client.get("/api/eval/monthly-reports", headers=auth()).json()
    assert listed["total"] == 3
    filtered = client.get(
        "/api/eval/monthly-reports?period_year=2027&period_month=1", headers=auth()
    ).json()
    assert filtered["total"] == 1
    assert filtered["items"][0]["id"] == str(third.id)
    assert filtered["items"][0]["status"] == "published"
    drafts = client.get("/api/eval/monthly-reports?status=draft", headers=auth()).json()
    assert {item["id"] for item in drafts["items"]} == {str(first.id), str(second.id)}
    invalid = client.get("/api/eval/monthly-reports?status=unknown", headers=auth())
    assert invalid.status_code == 422


def datetime_now(year: int, month: int):
    from datetime import datetime

    from app.timeutil import CST

    return datetime(year, month, 2, 9, 0, tzinfo=CST)
