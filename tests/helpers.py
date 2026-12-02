from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from app.services.generation import build_report
from app.services.tenants import DEMO_ORG_ID, DEMO_SITE_ID
from app.timeutil import CST, previous_month_period

EDITOR = "editor.one"
REVIEWER = "reviewer.two"
APPROVER = "reviewer.two"
APPROVE_PERMISSION = "eval.report.approve"


def make_report(db: Session, now: datetime | None = None, status: str = "draft"):
    now = now or datetime(2026, 12, 2, 9, 0, tzinfo=CST)
    period_start, period_end = previous_month_period(now)
    report = build_report(
        DEMO_ORG_ID, DEMO_SITE_ID, period_start, period_end, 1, "system:job"
    )
    report.status = status
    db.add(report)
    db.commit()
    db.refresh(report)
    return report


def auth(user: str = EDITOR, permissions: str = "", org: str | None = None) -> dict:
    values = {"X-User-Id": user, "X-Permissions": permissions}
    if org is not None:
        values["X-Org-Id"] = org
    return values


def publish_report(client, db, report_id, period: str | None = None):
    """Drive one draft through the whole happy path and return the final body."""
    path = f"/api/eval/monthly-reports/{report_id}"
    response = client.patch(
        path,
        json={"conclusion": f"{period or '本期'}整体质量稳定，两个失败模式已进入改进清单。"},
        headers=auth(EDITOR),
    )
    assert response.status_code == 200, response.text
    response = client.post(path + "/submit", headers=auth(EDITOR))
    assert response.status_code == 200, response.text
    response = client.post(
        path + "/approve", headers=auth(REVIEWER, APPROVE_PERMISSION)
    )
    assert response.status_code == 200, response.text
    response = client.post(path + "/publish", headers=auth(REVIEWER))
    assert response.status_code == 200, response.text
    return response.json()
