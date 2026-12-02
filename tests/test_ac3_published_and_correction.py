from __future__ import annotations

from tests.helpers import APPROVE_PERMISSION, auth, make_report, publish_report


def test_ac3_published_patch_returns_409(client, db):
    report = make_report(db)
    published = publish_report(client, db, report.id)
    assert published["status"] == "published"
    response = client.patch(
        f"/api/eval/monthly-reports/{report.id}",
        json={"conclusion": "发布后改结论"},
        headers=auth(),
    )
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "report_published_readonly"


def test_ac3_published_patch_numbers_returns_409(client, db):
    report = make_report(db)
    publish_report(client, db, report.id)
    response = client.patch(
        f"/api/eval/monthly-reports/{report.id}",
        json={"metrics": report.metrics},
        headers=auth(),
    )
    assert response.status_code == 409, response.text


def test_ac3_correction_v2_keeps_v1_and_v2_queryable(client, db):
    report = make_report(db)
    v1 = publish_report(client, db, report.id)
    assert v1["version"] == 1

    response = client.post(
        f"/api/eval/monthly-reports/{report.id}/corrections",
        json={"note": "更正一处统计口径"},
        headers=auth(),
    )
    assert response.status_code == 201, response.text
    v2 = response.json()
    assert v2["version"] == 2
    assert v2["status"] == "draft"
    assert v2["family_id"] == v1["family_id"]
    assert v2["supersedes_id"] == v1["id"]
    assert v2["metrics"]["data_revision"] == 2

    path_v2 = f"/api/eval/monthly-reports/{v2['id']}"
    response = client.patch(
        path_v2,
        json={"conclusion": "更正后的结论"},
        headers=auth(),
    )
    assert response.status_code == 200, response.text
    assert client.post(path_v2 + "/submit", headers=auth()).status_code == 200
    assert (
        client.post(
            path_v2 + "/approve", headers=auth("reviewer.two", APPROVE_PERMISSION)
        ).status_code
        == 200
    )
    response = client.post(path_v2 + "/publish", headers=auth("reviewer.two"))
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "published"

    first = client.get(f"/api/eval/monthly-reports/{v1['id']}", headers=auth())
    second = client.get(path_v2, headers=auth())
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["status"] == "published"
    assert second.json()["status"] == "published"
    assert first.json()["superseded_by_id"] == v2["id"]
    assert first.json()["pdf_object_key"] != second.json()["pdf_object_key"]

    listing = client.get("/api/eval/monthly-reports", headers=auth()).json()
    assert listing["total"] == 2
    assert {item["version"] for item in listing["items"]} == {1, 2}
    latest = client.get(
        "/api/eval/monthly-reports?latest_only=true", headers=auth()
    ).json()
    assert latest["total"] == 1
    assert latest["items"][0]["version"] == 2


def test_ac3_correction_requires_published_report(client, db):
    report = make_report(db)
    response = client.post(
        f"/api/eval/monthly-reports/{report.id}/corrections", headers=auth()
    )
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "correction_requires_published"
