from __future__ import annotations

from tests.helpers import auth, make_report


def test_each_edit_writes_one_revision(client, db):
    report = make_report(db)
    path = f"/api/eval/monthly-reports/{report.id}"
    body = {"conclusion": "第一版结论", "next_month_improvements": "扩充语料"}
    assert client.patch(path, json=body, headers=auth()).status_code == 200
    assert (
        client.patch(
            path,
            json={"conclusion": "第二版结论", "change_note": "复核后修订"},
            headers=auth(),
        ).status_code
        == 200
    )
    revisions = client.get(path + "/revisions", headers=auth()).json()
    assert revisions["total"] == 2
    first, second = revisions["items"]
    assert first["revision_no"] == 1
    assert second["revision_no"] == 2
    assert first["editor_id"] == "editor.one"
    assert first["before"]["conclusion"] == ""
    assert first["after"]["conclusion"] == "第一版结论"
    assert second["before"]["conclusion"] == "第一版结论"
    assert second["after"]["conclusion"] == "第二版结论"
    assert second["change_note"] == "复核后修订"
    assert second["edited_at"].endswith("+08:00")


def test_failure_mode_edit_is_audited_in_revision(client, db):
    report = make_report(db)
    code = report.failure_modes[0]["code"]
    original_name = report.failure_modes[0]["name"]
    response = client.patch(
        f"/api/eval/monthly-reports/{report.id}",
        json={"failure_modes": [{"code": code, "description": "补充复现步骤"}]},
        headers=auth(),
    )
    assert response.status_code == 200, response.text
    revisions = client.get(
        f"/api/eval/monthly-reports/{report.id}/revisions", headers=auth()
    ).json()
    assert revisions["total"] == 1
    after = revisions["items"][0]["after"]["failure_modes"]
    assert after[0]["name"] == original_name
    assert after[0]["description"] == "补充复现步骤"
