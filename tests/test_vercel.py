"""Vercel hosting: platform defaults and guardrails, visitor IP, shared rate limits,
Vercel Blob image storage, CDN caching and the deployment configuration files."""

from __future__ import annotations

import io
import json
import re
import tomllib
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from PIL import Image
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from starlette.requests import Request

from app import db as db_module
from app.admin import media as media_module
from app.admin import routes_auth
from app.admin.media import BlobMediaStorage
from app.config import VERCEL_UPLOAD_MAX_BYTES, Settings, get_settings
from app.db import make_engine, session_scope, utcnow
from app.dependencies import client_ip
from app.models import MediaFile, RateLimitHit
from app.routers import contact as contact_module
from app.security import BLOB_IMAGE_ORIGIN
from app.services import rate_limit
from app.services.rate_limit import DatabaseRateLimiter
from tests.helpers import admin_csrf, login
from tests.test_admin import item_id, png_bytes, post_news, text

ROOT = Path(__file__).resolve().parent.parent
NEON_POOLED = "postgresql://igo:pw@ep-calm-sun-123456-pooler.eu-central-1.aws.neon.tech/neondb?sslmode=require"
JSON = {"Accept": "application/json"}


def vercel_settings(**overrides) -> Settings:
    values = dict(_env_file=None, vercel=True, environment="production", secret_key="x" * 40,
                  email_backend="smtp", smtp_host="smtp.example.com", database_url=NEON_POOLED,
                  vercel_project_production_url="igo-solutions.vercel.app",
                  vercel_url="igo-solutions-a1b2c3.vercel.app")
    values.update(overrides)
    return Settings(**values)


# --------------------------------------------------------------------------- settings
def test_vercel_defaults():
    s = vercel_settings()
    assert s.media_storage == "blob"
    assert s.rate_limit_backend == "database"
    assert s.client_ip_header == "x-real-ip"
    assert s.upload_max_bytes == VERCEL_UPLOAD_MAX_BYTES
    # the image plus the form's other fields must stay under Vercel's 4.5 MB request limit
    assert s.upload_max_bytes + 512 * 1024 < 4_500_000
    assert not s.auto_migrate, "the build step migrates; cold starts must not"
    assert s.allowed_hosts[:2] == ["igosolutions.eu", "www.igosolutions.eu"]
    assert {"igo-solutions.vercel.app", "igo-solutions-a1b2c3.vercel.app"} <= set(s.allowed_hosts)


def test_vercel_preview_deployments():
    s = vercel_settings(environment="staging", email_backend="disabled")
    assert s.allowed_hosts == ["*"] and not s.indexable and not s.auto_migrate


def test_server_defaults_are_unchanged():
    s = Settings(_env_file=None)
    assert (s.media_storage, s.rate_limit_backend, s.client_ip_header) == ("local", "memory", "")
    assert s.upload_max_bytes == 8 * 1024 * 1024 and s.auto_migrate


@pytest.mark.parametrize("overrides,message", [
    ({"database_url": "sqlite:////tmp/igo.db"}, "PostgreSQL"),
    ({"environment": "staging", "email_backend": "console"}, "EMAIL_BACKEND"),
    ({"media_storage": "local"}, "MEDIA_STORAGE"),
    ({"upload_max_bytes": 5 * 1024 * 1024}, "UPLOAD_MAX_BYTES"),
])
def test_vercel_rejects_settings_that_cannot_work(overrides, message):
    with pytest.raises(ValidationError, match=message):
        vercel_settings(**overrides)


def test_neon_postgres_scheme_accepted_in_production():
    s = vercel_settings(database_url=NEON_POOLED.replace("postgresql://", "postgres://"))
    assert s.database_url.startswith("postgres://")


# --------------------------------------------------------------------------- visitor IP
def _request(headers: dict[str, str]) -> Request:
    return Request({"type": "http", "method": "GET", "path": "/", "query_string": b"",
                    "headers": [(k.encode(), v.encode()) for k, v in headers.items()],
                    "client": ("10.1.2.3", 5000)})


def test_client_ip_uses_platform_header_only_when_configured(monkeypatch):
    monkeypatch.setattr(get_settings(), "client_ip_header", "x-real-ip")
    assert client_ip(_request({"x-real-ip": "203.0.113.7"})) == "203.0.113.7"
    assert client_ip(_request({"x-real-ip": "203.0.113.7, 10.0.0.1"})) == "203.0.113.7"
    assert client_ip(_request({})) == "10.1.2.3", "falls back to the connection address"
    monkeypatch.setattr(get_settings(), "client_ip_header", "")
    assert client_ip(_request({"x-real-ip": "203.0.113.7"})) == "10.1.2.3", "header ignored unless trusted"


# --------------------------------------------------------------------------- shared rate limits
def test_database_rate_limiter_is_shared_between_instances():
    first, second = DatabaseRateLimiter("test", 3, 600), DatabaseRateLimiter("test", 3, 600)
    t0 = utcnow()
    assert first.hit("203.0.113.7", now=t0)[0]
    assert second.hit("203.0.113.7", now=t0 + timedelta(seconds=1))[0]
    assert first.hit("203.0.113.7", now=t0 + timedelta(seconds=2))[0]
    allowed, retry_after = second.hit("203.0.113.7", now=t0 + timedelta(seconds=3))
    assert not allowed and 590 <= retry_after <= 600
    assert first.hit("198.51.100.1", now=t0 + timedelta(seconds=3))[0], "other visitors are unaffected"
    assert DatabaseRateLimiter("other", 3, 600).hit("203.0.113.7", now=t0)[0], "buckets are separate"
    assert first.hit("203.0.113.7", now=t0 + timedelta(seconds=601))[0], "old attempts expire"
    with session_scope() as db:
        stale = db.scalar(select(func.count()).select_from(RateLimitHit).where(
            RateLimitHit.bucket == "test", RateLimitHit.created_at <= t0 + timedelta(seconds=1)))
        keys = db.scalars(select(RateLimitHit.key)).all()
    assert stale == 0, "expired attempts are deleted"
    assert keys and all(len(k) == 64 and "203.0.113" not in k for k in keys), "IP addresses stored hashed"


def test_database_rate_limiter_falls_back_when_database_is_down(monkeypatch):
    def unavailable():
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    monkeypatch.setattr(rate_limit, "session_scope", unavailable)
    limiter = DatabaseRateLimiter("test", 2, 600)
    assert limiter.hit("203.0.113.7")[0] and limiter.hit("203.0.113.7")[0]
    assert not limiter.hit("203.0.113.7")[0], "still limited, per process"


def test_contact_form_limit_with_database_backend(client, contact_form, monkeypatch):
    _, payload = contact_form
    limiter = DatabaseRateLimiter("contact", 2, 600)
    monkeypatch.setattr(contact_module, "contact_rate_limiter", lambda: limiter)
    for _ in range(2):
        assert client.post("/contact", data=payload, headers=JSON).status_code == 200
    resp = client.post("/contact", data=payload, headers=JSON)
    assert resp.status_code == 429 and "try again" in resp.json()["message"]


def test_login_limit_with_database_backend(client, admin_user, monkeypatch):
    limiter = DatabaseRateLimiter("login", 3, 600)
    monkeypatch.setattr(routes_auth, "login_rate_limiter", lambda: limiter)
    for _ in range(3):
        login(client, "x@example.com", "wrong-password-123")
    assert login(client, admin_user["email"], admin_user["password"]).status_code == 429


# --------------------------------------------------------------------------- Vercel Blob images
class FakeBlob:
    """Stands in for vercel.blob.sync (same put_blob/delete_blob signatures)."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.deleted: list[str] = []
        self.fail = False

    def put_blob(self, pathname, body, *, access, content_type=None, cache_control_max_age=None,
                 add_random_suffix=False, allow_overwrite=False, content_length=None):
        if self.fail:
            raise RuntimeError("blob service unavailable")
        assert access == "public" and content_type == "image/webp"
        assert cache_control_max_age == 365 * 24 * 60 * 60 and not allow_overwrite
        url = f"https://abc123xyz.public.blob.vercel-storage.com/{pathname}"
        self.files[url] = bytes(body)
        return SimpleNamespace(url=url, pathname=pathname)

    def delete_blob(self, url_or_pathname, *, if_match=None):
        for url in [url_or_pathname] if isinstance(url_or_pathname, str) else url_or_pathname:
            self.deleted.append(url)
            self.files.pop(url, None)


@pytest.fixture
def blob(monkeypatch) -> FakeBlob:
    fake = FakeBlob()
    monkeypatch.setattr(get_settings(), "media_storage", "blob")
    monkeypatch.setattr(media_module, "_storage", BlobMediaStorage(fake))
    return fake


BLOB_URL = r"https://abc123xyz\.public\.blob\.vercel-storage\.com/media/[0-9a-f]{32}"


def test_cover_image_is_stored_in_blob(admin_client, client, blob):
    nid = item_id(post_news(admin_client, {"cover_alt": "Container cranes at sunrise"}, image=png_bytes()))
    assert len(blob.files) == 2
    for data in blob.files.values():
        assert Image.open(io.BytesIO(data)).format == "WEBP"
    with session_scope() as db:
        media = db.scalar(select(MediaFile))
        assert re.fullmatch(BLOB_URL + r"\.webp", media.url)
        assert re.fullmatch(BLOB_URL + r"-800\.webp", media.small_url)
    media_dir = get_settings().media_dir
    assert not media_dir.exists() or not any(media_dir.iterdir()), "nothing written to the local disk"

    page = client.get("/news/igo-opens-new-delivery-centre")
    assert re.search(rf'<figure class="article-cover">\s*<img src="{BLOB_URL}\.webp"', page.text)
    assert BLOB_IMAGE_ORIGIN in page.headers["content-security-policy"]
    assert re.search(BLOB_URL + r"-800\.webp", admin_client.get(f"/admin/news/{nid}").text)


def test_blob_images_are_deleted_when_replaced_or_deleted(admin_client, blob):
    nid = item_id(post_news(admin_client, {"cover_alt": "First"}, image=png_bytes()))
    first = set(blob.files)
    post_news(admin_client, {"cover_alt": "Second"}, action="save", path=f"/admin/news/{nid}",
              image=png_bytes(color=(247, 130, 12)))
    assert first <= set(blob.deleted) and first.isdisjoint(blob.files), "old image removed"
    token = admin_csrf(admin_client)
    admin_client.post(f"/admin/news/{nid}/trash", data={"csrf_token": token})
    admin_client.post(f"/admin/news/{nid}/delete", data={"csrf_token": token})
    assert not blob.files
    with session_scope() as db:
        assert db.scalar(select(MediaFile)) is None


def test_blob_outage_gives_a_clear_message(admin_client, blob):
    blob.fail = True
    resp = post_news(admin_client, {"cover_alt": "Alt text"}, image=png_bytes())
    assert resp.status_code == 422 and "could not be stored" in text(resp)
    with session_scope() as db:
        assert db.scalar(select(MediaFile)) is None


def test_upload_limit_message_on_vercel(admin_client, monkeypatch):
    monkeypatch.setattr(get_settings(), "upload_max_bytes", VERCEL_UPLOAD_MAX_BYTES)
    resp = post_news(admin_client, {"cover_alt": "Alt text"}, image=b"\0" * (VERCEL_UPLOAD_MAX_BYTES + 1))
    assert resp.status_code == 422 and "larger than 3.5 MB" in text(resp)


def test_blob_mode_serves_no_local_media(monkeypatch):
    from app.main import create_app
    monkeypatch.setattr(get_settings(), "media_storage", "blob")
    blob_app = create_app()
    assert not any(getattr(r, "path", None) == "/media" for r in blob_app.routes)


def test_local_mode_csp_does_not_allow_blob(client):
    assert BLOB_IMAGE_ORIGIN not in client.get("/").headers["content-security-policy"]


# --------------------------------------------------------------------------- CDN caching
def test_static_files_can_be_cached_by_the_cdn(client):
    versioned = client.get("/static/css/style.css?v=abc123")
    assert versioned.status_code == 200
    assert "s-maxage=31536000" in versioned.headers["cache-control"]
    assert "s-maxage=3600" in client.get("/static/css/style.css").headers["cache-control"]


def test_pages_are_not_cached_by_the_cdn(client):
    # pages carry a per-request CSP nonce; the contact form also carries a CSRF token
    for path in ("/", "/contact", "/admin/login"):
        assert "s-maxage" not in client.get(path).headers.get("cache-control", "")


# --------------------------------------------------------------------------- database driver
def test_pooled_neon_connections_disable_prepared_statements(monkeypatch):
    captured: dict = {}
    monkeypatch.setattr(db_module, "create_engine", lambda url, **kw: captured.update(kw))
    make_engine(NEON_POOLED)
    assert captured["connect_args"] == {"prepare_threshold": None}
    make_engine(NEON_POOLED.replace("-pooler", ""))
    assert captured["connect_args"] == {}


def test_init_db_migrates_through_the_direct_connection(monkeypatch):
    from app import cli, migrate
    calls = []
    monkeypatch.setattr(migrate, "run_migrations", lambda url=None: calls.append(url))
    monkeypatch.setenv("DATABASE_URL_UNPOOLED", "postgresql://igo:pw@ep-direct.neon.tech/neondb")
    assert cli.main(["init-db"]) == 0
    assert calls == ["postgresql://igo:pw@ep-direct.neon.tech/neondb"]


# --------------------------------------------------------------------------- deployment files
def _requirements() -> list[str]:
    lines = (ROOT / "requirements.txt").read_text().splitlines()
    return [ln.strip() for ln in lines if ln.strip() and not ln.startswith("#")]


def test_pyproject_dependencies_match_requirements():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())
    assert project["project"]["dependencies"] == _requirements()


def test_vercel_project_configuration():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())
    vercel = project["tool"]["vercel"]
    assert vercel["entrypoint"] == "app.main:app"
    assert vercel["scripts"]["build"] == "python -m app.cli init-db"
    from app.main import app as entrypoint
    assert isinstance(entrypoint, FastAPI)

    config = json.loads((ROOT / "vercel.json").read_text())
    function = config["functions"]["app/main.py"]
    assert function["maxDuration"] <= 60 and config["regions"]
    for folder in ("tests", "docs", "var", ".venv"):
        assert f"{folder}/**" in function["excludeFiles"]
    assert (ROOT / ".python-version").read_text().strip() == "3.13"


def test_secrets_are_never_uploaded_to_vercel():
    ignored = (ROOT / ".vercelignore").read_text().splitlines()
    assert ".env" in ignored and "var/" in ignored and ".venv/" in ignored
