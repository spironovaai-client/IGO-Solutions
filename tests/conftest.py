"""Shared fixtures.

Tests use a throwaway SQLite database by default. Set TEST_DATABASE_URL to run the
same suite against PostgreSQL, e.g.
    TEST_DATABASE_URL=postgresql://igo@127.0.0.1:5432/igo_test pytest
(the database's tables are dropped and recreated).
"""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="igo-tests-"))
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("EMAIL_BACKEND", "console")
os.environ.setdefault("SECRET_KEY", "test-secret-key-0123456789abcdef-0123456789")
os.environ.setdefault("CONTACT_MIN_FILL_SECONDS", "0")
os.environ["MEDIA_DIR"] = str(_TMP / "media")
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_TMP / 'test.db'}"

if os.environ.get("TEST_DATABASE_URL"):
    from sqlalchemy import text as _sql

    from app import models as _models  # noqa: F401
    from app.db import Base as _Base, make_engine as _make_engine
    _eng = _make_engine(os.environ["DATABASE_URL"])
    with _eng.begin() as _conn:
        _Base.metadata.drop_all(_conn)
        _conn.execute(_sql("DROP TABLE IF EXISTS alembic_version"))
    _eng.dispose()

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import delete  # noqa: E402

from app import dependencies  # noqa: E402
from app.admin.auth import login_rate_limiter  # noqa: E402
from app.db import session_scope  # noqa: E402
from app.main import app  # noqa: E402  (runs migrations + seeds on import)
from app.models import (  # noqa: E402
    AdminSession, AuditLog, JobRecord, LeaderRecord, MediaFile, NewsRecord, RateLimitHit, User,
    bump_content_version,
)
from tests.helpers import ADMIN_PASSWORD, HR_PASSWORD, csrf_from, login, make_user  # noqa: E402
from app.services import email_service as email_module  # noqa: E402
from app.services.content_loader import get_repository  # noqa: E402
from app.services.db_content import seed_if_empty  # noqa: E402

def reset_database() -> None:
    from app.config import get_settings
    media = get_settings().media_dir
    if media.exists():
        for f in media.iterdir():
            f.unlink()
    with session_scope() as db:
        for model in (AuditLog, AdminSession, NewsRecord, JobRecord, LeaderRecord, MediaFile, RateLimitHit, User):
            db.execute(delete(model))
        seed_if_empty(db)
        bump_content_version(db)
    get_repository().invalidate()


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    monkeypatch.setattr(email_module, "OUTBOX", tmp_path / "outbox")
    dependencies.contact_rate_limiter().reset()
    login_rate_limiter().reset()
    reset_database()
    yield


@pytest.fixture
def client() -> TestClient:
    return TestClient(app, base_url="http://testserver", follow_redirects=False)


@pytest.fixture
def admin_user() -> dict:
    uid = make_user("admin@igosolutions.eu", ADMIN_PASSWORD, "admin", "Asha Admin")
    return {"id": uid, "email": "admin@igosolutions.eu", "password": ADMIN_PASSWORD}


@pytest.fixture
def hr_user() -> dict:
    uid = make_user("hr@igosolutions.eu", HR_PASSWORD, "hr", "Hari HR")
    return {"id": uid, "email": "hr@igosolutions.eu", "password": HR_PASSWORD}


@pytest.fixture
def admin_client(client, admin_user) -> TestClient:
    resp = login(client, admin_user["email"], admin_user["password"])
    assert resp.status_code == 303, resp.text
    return client


@pytest.fixture
def hr_client(client, hr_user) -> TestClient:
    resp = login(client, hr_user["email"], hr_user["password"])
    assert resp.status_code == 303, resp.text
    return client


@pytest.fixture
def contact_form(client):
    """Load the contact page and return (token, valid_payload)."""
    resp = client.get("/contact")
    assert resp.status_code == 200
    token = csrf_from(resp.text)
    payload = {
        "csrf_token": token,
        "website_url": "",
        "full_name": "Ada Lovelace",
        "email": "ada@example.com",
        "phone": "+44 20 7946 0000",
        "company": "Analytical Engines Ltd",
        "subject": "demo",
        "interest": "product:i-cats",
        "message": "We would like a demonstration of i-CATS for our terminal.",
        "privacy_consent": "on",
    }
    return token, payload
