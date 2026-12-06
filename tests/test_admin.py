"""Admin dashboard: authentication, permissions, News & Careers workflows, uploads, users."""

from __future__ import annotations

import html
import io
import json
import re
from datetime import date, timedelta

import pytest
from PIL import Image
from sqlalchemy import select

from app import db as database
from app.admin.auth import hash_password, password_problems, safe_next
from app.config import get_settings
from app.db import session_scope, utcnow
from app.models import AdminSession, AuditLog, JobRecord, MediaFile, User, bump_content_version
from app.services.content_loader import get_repository
from tests.helpers import ADMIN_PASSWORD, admin_csrf, csrf_from, login, make_user


def png_bytes(width=1200, height=675, color=(2, 119, 196)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buf, "PNG")
    return buf.getvalue()


JOB = {
    "title": "Python Developer", "summary": "Build FastAPI services for terminal operations software.",
    "location": "Chennai, India", "employment_type": "Full-time", "experience": "3–6 years",
    "vacancy_status": "open", "closing_date": "", "skills": "Python\nFastAPI\nPostgreSQL",
    "responsibilities": "Design REST APIs\nWrite automated tests", "skills_note": "", "slug": "",
    "seo_title": "", "seo_description": "", "legacy_urls": "", "pending": "", "sources": "", "sort_order": "0",
}

NEWS = {
    "title": "IGO opens new delivery centre", "category": "Company news", "article_date": "2026-11-10",
    "date_precision": "day", "summary": "IGO Solutions has opened a new delivery centre to support terminal customers.",
    "body": "First paragraph of the announcement.\n\nSecond paragraph with more detail.", "topics": "Growth",
    "modules": "", "rights_note": "", "cover_alt": "", "slug": "", "seo_title": "", "seo_description": "",
    "legacy_urls": "", "pending": "", "sources": "", "sort_order": "0",
}


def post_job(client, data=None, action="publish", path="/admin/careers/new"):
    payload = {**JOB, **(data or {}), "csrf_token": admin_csrf(client), "action": action}
    return client.post(path, data=payload)


def post_news(client, data=None, action="publish", path="/admin/news/new", image: bytes | None = None,
              filename="cover.png"):
    payload = {**NEWS, **(data or {}), "csrf_token": admin_csrf(client), "action": action}
    files = {"cover_image": (filename, image, "image/png")} if image is not None else None
    return client.post(path, data=payload, files=files)


def text(resp) -> str:
    """Response body with HTML entities decoded (e.g. &#39; -> ')."""
    return html.unescape(resp.text)


def anonymous(client):
    return type(client)(client.app, base_url="http://testserver", follow_redirects=False)


def item_id(resp) -> int:
    return int(re.search(r"/(\d+)$", resp.headers["location"]).group(1))


# --------------------------------------------------------------------------- authentication
def test_admin_requires_login(client):
    resp = client.get("/admin/careers")
    assert resp.status_code == 303
    assert resp.headers["location"] == "/admin/login?next=/admin/careers"


def test_login_sets_secure_session_cookie(client, admin_user):
    resp = login(client, admin_user["email"], admin_user["password"])
    assert resp.status_code == 303 and resp.headers["location"] == "/admin"
    cookie = [c for c in resp.headers.get_list("set-cookie") if c.startswith("igo_admin=")][0]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and "Path=/admin" in cookie
    page = client.get("/admin")
    assert page.status_code == 200 and "Welcome back, Asha" in page.text


def test_session_token_is_stored_hashed(client, admin_user):
    login(client, admin_user["email"], admin_user["password"])
    token = client.cookies.get("igo_admin")
    with session_scope() as db:
        ids = db.scalars(select(AdminSession.id)).all()
    assert ids and token not in ids and all(len(i) == 64 for i in ids)


def test_signing_in_again_replaces_previous_session(client, admin_user):
    login(client, admin_user["email"], admin_user["password"])
    # A signed-in user is redirected away from the login page, so fetch a fresh login
    # form elsewhere and post it while the old session cookie is still present.
    other = anonymous(client)
    token = csrf_from(other.get("/admin/login").text)
    client.cookies.set("igo_admin_login", other.cookies.get("igo_admin_login"), path="/admin")
    resp = client.post("/admin/login", data={"csrf_token": token, "email": admin_user["email"],
                                             "password": admin_user["password"]})
    assert resp.status_code == 303
    with session_scope() as db:
        assert len(db.scalars(select(AdminSession.id)).all()) == 1


def test_wrong_password_is_rejected_generically(client, admin_user):
    resp = login(client, admin_user["email"], "not-the-password")
    assert resp.status_code == 400
    assert "email address or password is incorrect" in resp.text
    unknown = login(client, "nobody@igosolutions.eu", "whatever-password")
    assert "email address or password is incorrect" in unknown.text
    with session_scope() as db:
        assert db.scalar(select(AuditLog).where(AuditLog.action == "login_failed")) is not None


def test_account_locks_after_repeated_failures(client, admin_user):
    for _ in range(get_settings().admin_max_failed_logins):
        login(client, admin_user["email"], "wrong-password-123")
    resp = login(client, admin_user["email"], admin_user["password"])
    assert resp.status_code == 400 and "Too many failed attempts" in resp.text


def test_login_rate_limited_per_ip(client, admin_user):
    for _ in range(10):
        login(client, "x@example.com", "wrong-password-123")
    assert login(client, admin_user["email"], admin_user["password"]).status_code == 429


def test_login_requires_csrf(client, admin_user):
    resp = client.post("/admin/login", data={"email": admin_user["email"], "password": admin_user["password"]})
    assert resp.status_code == 400 and "expired" in resp.text


def test_login_next_cannot_redirect_offsite(client, admin_user):
    token = csrf_from(client.get("/admin/login").text)
    resp = client.post("/admin/login", data={"csrf_token": token, "email": admin_user["email"],
                                             "password": admin_user["password"], "next": "//evil.example"})
    assert resp.headers["location"] == "/admin"
    for bad in ("https://evil.example", "//evil.example", "/admin\\..\\", "/news", None):
        assert safe_next(bad) == "/admin"
    assert safe_next("/admin/careers") == "/admin/careers"


def test_logout_requires_csrf_and_ends_session(admin_client):
    assert admin_client.post("/admin/logout").status_code == 400
    token = admin_csrf(admin_client)
    resp = admin_client.post("/admin/logout", data={"csrf_token": token})
    assert resp.status_code == 303
    assert admin_client.get("/admin").status_code == 303
    with session_scope() as db:
        assert db.scalar(select(AdminSession)) is None


def test_idle_session_expires(admin_client):
    with session_scope() as db:
        sess = db.scalar(select(AdminSession))
        sess.last_seen_at = utcnow() - timedelta(minutes=get_settings().admin_session_idle_minutes + 1)
    assert admin_client.get("/admin").status_code == 303


def test_admin_post_requires_csrf(admin_client):
    resp = admin_client.post("/admin/careers/new", data={**JOB, "action": "publish"})
    assert resp.status_code == 400 and "This form expired" in text(resp)


def test_admin_pages_are_private(admin_client):
    resp = admin_client.get("/admin/careers")
    assert resp.headers["cache-control"] == "no-store, no-transform"
    assert "content-encoding" not in resp.headers, "admin pages must never be compressed (BREACH)"
    assert "noindex" in resp.headers["x-robots-tag"]
    assert '<meta name="robots" content="noindex, nofollow">' in resp.text


def test_robots_disallows_admin_in_production(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "environment", "production")
    assert "Disallow: /admin" in client.get("/robots.txt").text


def test_password_hashing_and_policy():
    h = hash_password("Harbour-Crane-Signal-2026")
    assert h.startswith("$argon2id$")
    assert password_problems("short") and password_problems("password1234")
    assert password_problems("asha.admin-2026-secure", "asha.admin@igosolutions.eu")
    assert not password_problems("Harbour-Crane-Signal-2026", "asha@igosolutions.eu")


# --------------------------------------------------------------------------- permissions
def test_hr_can_only_manage_careers(hr_client):
    assert hr_client.get("/admin").status_code == 200
    assert hr_client.get("/admin/careers").status_code == 200
    for path in ("/admin/news", "/admin/news/new", "/admin/users", "/admin/activity"):
        resp = hr_client.get(path)
        assert resp.status_code == 403, path
        assert "You don't have access" in text(resp)
    nav = hr_client.get("/admin").text
    assert 'href="/admin/news"' not in nav and 'href="/admin/users"' not in nav


def test_hr_cannot_trash_news_via_generic_route(hr_client):
    token = admin_csrf(hr_client)
    resp = hr_client.post("/admin/news/1/trash", data={"csrf_token": token})
    assert resp.status_code == 403


# --------------------------------------------------------------------------- careers
def test_draft_vacancy_is_not_public_until_published(admin_client, client):
    resp = post_job(admin_client, action="save")
    assert resp.status_code == 303
    jid = item_id(resp)
    assert client.get("/careers/python-developer").status_code == 404
    assert "Python Developer" not in client.get("/careers").text
    edit = admin_client.get(f"/admin/careers/{jid}")
    assert "Draft" in edit.text
    resp = post_job(admin_client, action="publish", path=f"/admin/careers/{jid}")
    assert resp.status_code == 303
    page = client.get("/careers/python-developer")
    assert page.status_code == 200 and "Design REST APIs" in page.text
    assert "Python Developer" in client.get("/careers").text
    assert "/careers/python-developer" in client.get("/sitemap.xml").text


def test_open_vacancy_gets_jobposting_structured_data(admin_client, client):
    closing = (date.today() + timedelta(days=30)).isoformat()
    post_job(admin_client, {"closing_date": closing})
    html = client.get("/careers/python-developer").text
    blocks = [json.loads(b) for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)]
    posting = next(b for b in blocks if b["@type"] == "JobPosting")
    assert posting["validThrough"].startswith(closing) and posting["employmentType"] == "FULL_TIME"
    assert posting["jobLocation"]["address"]["addressCountry"] == "India"
    # unverified vacancies never get JobPosting data
    unverified = client.get("/careers/java-developer").text
    assert '"JobPosting"' not in unverified


def test_vacancy_validation_errors(admin_client):
    resp = post_job(admin_client, {"title": "", "summary": "short"})
    assert resp.status_code == 422
    assert "Please enter the job title" in resp.text and "too short" in resp.text
    past = (date.today() - timedelta(days=1)).isoformat()
    resp = post_job(admin_client, {"closing_date": past})
    assert resp.status_code == 422 and "closing date is in the past" in resp.text
    resp = post_job(admin_client, {"slug": "java-developer"})
    assert resp.status_code == 422 and "already uses this web address" in resp.text


def test_changing_slug_keeps_old_address_working(admin_client, client):
    jid = item_id(post_job(admin_client))
    post_job(admin_client, {"slug": "senior-python-developer"}, action="save", path=f"/admin/careers/{jid}")
    old = client.get("/careers/python-developer")
    assert old.status_code == 301 and old.headers["location"] == "/careers/senior-python-developer"
    assert client.get("/careers/senior-python-developer").status_code == 200


def test_trash_restore_and_delete_vacancy(admin_client, client):
    jid = item_id(post_job(admin_client))
    token = admin_csrf(admin_client)
    assert admin_client.post(f"/admin/careers/{jid}/delete", data={"csrf_token": token}).status_code == 303
    assert client.get("/careers/python-developer").status_code == 200, "delete must require trash first"
    admin_client.post(f"/admin/careers/{jid}/trash", data={"csrf_token": token})
    assert client.get("/careers/python-developer").status_code == 404
    assert "Python Developer" in admin_client.get("/admin/careers?tab=trash").text
    admin_client.post(f"/admin/careers/{jid}/restore", data={"csrf_token": token})
    assert client.get("/careers/python-developer").status_code == 200
    admin_client.post(f"/admin/careers/{jid}/trash", data={"csrf_token": token})
    admin_client.post(f"/admin/careers/{jid}/delete", data={"csrf_token": token})
    with session_scope() as db:
        assert db.get(JobRecord, jid) is None


def test_hr_can_publish_vacancy(hr_client, client):
    assert post_job(hr_client).status_code == 303
    assert client.get("/careers/python-developer").status_code == 200


def test_closing_a_vacancy_updates_public_page(admin_client, client):
    jid = item_id(post_job(admin_client))
    post_job(admin_client, {"vacancy_status": "closed"}, action="save", path=f"/admin/careers/{jid}")
    html = client.get("/careers/python-developer").text
    assert "This vacancy is now closed" in html and '"JobPosting"' not in html


def test_preview_shows_unpublished_draft(admin_client, client):
    jid = item_id(post_job(admin_client, action="save"))
    resp = admin_client.get(f"/admin/careers/{jid}/preview")
    assert resp.status_code == 200
    assert "Preview" in resp.text and "Back to editor" in resp.text and "Python Developer" in resp.text
    assert 'content="noindex, nofollow"' in resp.text
    assert anonymous(client).get(f"/admin/careers/{jid}/preview").status_code == 303


# --------------------------------------------------------------------------- news + images
def test_publish_article_with_cover_image(admin_client, client):
    resp = post_news(admin_client, {"cover_alt": "IGO office building at dusk"}, image=png_bytes())
    assert resp.status_code == 303, resp.text
    page = client.get("/news/igo-opens-new-delivery-centre")
    assert page.status_code == 200
    src = re.search(r'<figure class="article-cover">\s*<img src="(/media/[0-9a-f]{32}\.webp)"', page.text)
    assert src and 'alt="IGO office building at dusk"' in page.text
    img = client.get(src.group(1))
    assert img.status_code == 200 and img.headers["content-type"] == "image/webp"
    assert "immutable" in img.headers["cache-control"]
    assert "Second paragraph with more detail." in page.text
    assert "igo-opens-new-delivery-centre" in client.get("/news").text


def test_image_requires_description(admin_client):
    resp = post_news(admin_client, image=png_bytes())
    assert resp.status_code == 422 and "describe the image" in resp.text


@pytest.mark.parametrize("data,filename,message", [
    (b"%PDF-1.7 not an image", "file.png", "isn't a supported image"),
    (png_bytes(300, 200), "small.png", "too small"),
])
def test_bad_uploads_rejected(admin_client, data, filename, message):
    resp = post_news(admin_client, {"cover_alt": "Alt text"}, image=data, filename=filename)
    assert resp.status_code == 422 and message in text(resp)
    with session_scope() as db:
        assert db.scalar(select(MediaFile)) is None


def test_replacing_and_deleting_cover_cleans_up_files(admin_client):
    nid = item_id(post_news(admin_client, {"cover_alt": "First"}, image=png_bytes()))
    media_dir = get_settings().media_dir
    first = set(p.name for p in media_dir.iterdir())
    post_news(admin_client, {"cover_alt": "Second"}, action="save", path=f"/admin/news/{nid}",
              image=png_bytes(color=(247, 130, 12)))
    second = set(p.name for p in media_dir.iterdir())
    assert first.isdisjoint(second), "old image files should be removed"
    token = admin_csrf(admin_client)
    admin_client.post(f"/admin/news/{nid}/trash", data={"csrf_token": token})
    admin_client.post(f"/admin/news/{nid}/delete", data={"csrf_token": token})
    assert not any(media_dir.iterdir())
    with session_scope() as db:
        assert db.scalar(select(MediaFile)) is None


def test_news_seo_description_falls_back_to_summary(admin_client, client):
    post_news(admin_client)
    html = client.get("/news/igo-opens-new-delivery-centre").text
    assert 'name="description" content="IGO Solutions has opened a new delivery centre' in html


def test_unpublish_article(admin_client, client):
    nid = item_id(post_news(admin_client))
    post_news(admin_client, action="unpublish", path=f"/admin/news/{nid}")
    assert client.get("/news/igo-opens-new-delivery-centre").status_code == 404


def test_seeded_content_is_editable(admin_client, client):
    with session_scope() as db:
        jid = db.scalar(select(JobRecord.id).where(JobRecord.slug == "java-developer"))
    edit = admin_client.get(f"/admin/careers/{jid}")
    assert "Java 8" in edit.text
    # the edit form pre-fills existing old addresses; submit them as an editor would
    post_job(admin_client, {"title": "Java Developer", "slug": "java-developer", "legacy_urls": "/JAVA.html",
                            "summary": "Updated summary for the Java role."}, action="save", path=f"/admin/careers/{jid}")
    assert "Updated summary for the Java role." in client.get("/careers/java-developer").text
    legacy = client.get("/JAVA.html")
    assert legacy.status_code == 301 and legacy.headers["location"] == "/careers/java-developer"


# --------------------------------------------------------------------------- users & account
def test_admin_creates_hr_user_who_can_sign_in(admin_client, client):
    token = admin_csrf(admin_client)
    weak = admin_client.post("/admin/users/new", data={"csrf_token": token, "full_name": "Priya",
                                                       "email": "priya@igosolutions.eu", "role": "hr",
                                                       "password": "short"})
    assert weak.status_code == 422 and "at least 12 characters" in weak.text
    ok = admin_client.post("/admin/users/new", data={"csrf_token": token, "full_name": "Priya Raman",
                                                     "email": "Priya@IGOsolutions.eu", "role": "hr",
                                                     "password": "Tidal-Berth-Window-42"})
    assert ok.status_code == 303
    dup = admin_client.post("/admin/users/new", data={"csrf_token": token, "full_name": "Priya Two",
                                                      "email": "priya@igosolutions.eu", "role": "hr",
                                                      "password": "Tidal-Berth-Window-42"})
    assert "already exists" in dup.text
    other = anonymous(client)
    assert login(other, "priya@igosolutions.eu", "Tidal-Berth-Window-42").status_code == 303
    assert other.get("/admin/news").status_code == 403


def test_last_admin_and_self_guards(admin_client, admin_user):
    token = admin_csrf(admin_client)
    resp = admin_client.post(f"/admin/users/{admin_user['id']}", data={
        "csrf_token": token, "full_name": "Asha Admin", "role": "hr", "is_active": "1"})
    assert resp.status_code == 422 and "only active administrator" in resp.text
    resp = admin_client.post(f"/admin/users/{admin_user['id']}", data={
        "csrf_token": token, "full_name": "Asha Admin", "role": "admin"})
    assert resp.status_code == 422 and "can't deactivate your own account" in text(resp)


def test_deactivating_and_resetting_revokes_sessions(admin_client, hr_user, client):
    hr = anonymous(client)
    login(hr, hr_user["email"], hr_user["password"])
    assert hr.get("/admin").status_code == 200
    token = admin_csrf(admin_client)
    admin_client.post(f"/admin/users/{hr_user['id']}", data={
        "csrf_token": token, "full_name": "Hari HR", "role": "hr", "is_active": "1",
        "new_password": "Brand-New-Pass-Phrase-9"})
    assert hr.get("/admin").status_code == 303, "password reset must sign the user out"
    assert login(hr, hr_user["email"], "Brand-New-Pass-Phrase-9").status_code == 303
    admin_client.post(f"/admin/users/{hr_user['id']}", data={
        "csrf_token": token, "full_name": "Hari HR", "role": "hr"})
    assert hr.get("/admin").status_code == 303
    assert login(hr, hr_user["email"], "Brand-New-Pass-Phrase-9").status_code == 400


def test_change_own_password(admin_client, admin_user):
    token = admin_csrf(admin_client)
    bad = admin_client.post("/admin/account/password", data={
        "csrf_token": token, "current_password": "wrong", "new_password": "Another-Strong-Phrase-1",
        "confirm_password": "Another-Strong-Phrase-1"})
    assert bad.status_code == 422 and "current password is incorrect" in bad.text
    ok = admin_client.post("/admin/account/password", data={
        "csrf_token": token, "current_password": ADMIN_PASSWORD, "new_password": "Another-Strong-Phrase-1",
        "confirm_password": "Another-Strong-Phrase-1"})
    assert ok.status_code == 303
    assert admin_client.get("/admin").status_code == 200, "current session stays signed in"


def test_activity_log_records_changes(admin_client):
    post_job(admin_client)
    page = admin_client.get("/admin/activity")
    assert page.status_code == 200
    assert "Signed in" in page.text and "Vacancy: “Python Developer” created" in page.text


# --------------------------------------------------------------------------- freshness & resilience
def test_changes_from_another_worker_appear(client):
    repo = get_repository()
    with session_scope() as db:
        db.add(JobRecord(slug="qa-engineer", title="QA Engineer", summary="Test terminal software releases.",
                         status="published", published_at=utcnow(), vacancy_status="open", skills=[],
                         responsibilities=[], legacy_urls=[], sources=[], pending=[]))
        bump_content_version(db)
    repo._next_db_check = 0  # simulate the 1-second check interval elapsing
    assert client.get("/careers/qa-engineer").status_code == 200


def test_site_survives_database_outage(client, monkeypatch):
    repo = get_repository()
    before = len(repo.jobs.published())

    def broken():
        raise database.get_engine().dialect.dbapi.OperationalError("database is down")

    monkeypatch.setattr(database, "SessionLocal", broken)
    repo.invalidate()
    assert len(repo.jobs.published()) == before
    assert any("database content unavailable" in e for e in repo.report.errors)
    assert client.get("/careers").status_code == 200
    assert client.get("/careers/java-developer").status_code == 200


def test_cli_creates_user(capsys, monkeypatch):
    from app.cli import main
    monkeypatch.setenv("IGO_ADMIN_PASSWORD", "Cli-Created-Passphrase-1")
    assert main(["create-user", "--email", "ops@igosolutions.eu", "--name", "Ops", "--role", "admin"]) == 0
    with session_scope() as db:
        user = db.scalar(select(User).where(User.email == "ops@igosolutions.eu"))
        assert user and user.role == "admin"
    _ = make_user
