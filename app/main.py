from __future__ import annotations

from fastapi import FastAPI

from .api import reports
from .config import get_settings
from .db import get_engine
from .errors import install_error_handlers
from .models import Base
from .schemas import HealthOut
from .timeutil import iso_cst, utcnow

DESCRIPTION = """
Quality monthly report lifecycle for the member space platform.

* State machine: generating -> draft -> in_review -> approved -> published;
  a rejection moves in_review back to draft and requires a reason.
* The monthly job creates the previous month draft on day 2 at 09:00 and
  notifies reviewers through the in-app notification stub.
* Published reports are read-only; corrections are published as a new version.
"""


def create_app() -> FastAPI:
    app = FastAPI(
        title="Quality Monthly Report Lifecycle",
        version="1.0.0",
        description=DESCRIPTION,
    )
    install_error_handlers(app)
    app.include_router(reports.router)

    @app.get("/healthz", response_model=HealthOut, tags=["ops"])
    def healthz() -> HealthOut:
        return HealthOut(
            status="ok",
            service="monthly-report-lifecycle",
            time=iso_cst(utcnow()),
        )

    if get_settings().auto_create_schema:
        Base.metadata.create_all(get_engine())
    return app


app = create_app()
