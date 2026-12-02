from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_TMP = Path(tempfile.mkdtemp(prefix="monthly-report-tests-"))
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL") or (
    f"sqlite+pysqlite:///{(_TMP / 'test.db').as_posix()}"
)
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ.setdefault("REPORT_STORAGE_ROOT", str(_TMP / "storage"))
os.environ["REPORT_REVIEWERS"] = "reviewer.one"
os.environ.pop("AUTO_CREATE_SCHEMA", None)
os.environ.pop("PDF_BACKEND", None)

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import get_engine, get_session_factory  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Base  # noqa: E402

EDITOR = "editor.one"
REVIEWER = "reviewer.two"
PUBLISHER = "publisher.three"


def headers(user: str = EDITOR, permissions: str = "", org: str | None = None) -> dict:
    values = {"X-User-Id": user, "X-Permissions": permissions}
    if org is not None:
        values["X-Org-Id"] = org
    return values


@pytest.fixture(scope="session", autouse=True)
def _migrate() -> None:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    command.upgrade(config, "head")


@pytest.fixture(autouse=True)
def _clean_database(_migrate) -> None:
    get_engine()
    yield
    engine = get_engine()
    with engine.begin() as connection:
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(table.delete())


@pytest.fixture()
def db():
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client():
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client
