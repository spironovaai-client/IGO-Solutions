"""API security suite: every endpoint is inventoried, classified and attacked.

If you add a route, add it to SECURITY_INVENTORY with its access policy. The suite
fails for unclassified routes, so no endpoint can ship without a security decision.
"""

from __future__ import annotations

import html
import re

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import select
from starlette.applications import Starlette
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import PlainTextResponse
from starlette.routing import Mount, Route

from app.config import Settings, get_settings
from app.db import session_scope
from app.main import app
from app.models import JobRecord, bump_content_version
from app.services.content_loader import get_repository
from tests.helpers import admin_csrf, csrf_from

# --------------------------------------------------------------------------- inventory
# policy: public | public-form (CSRF + rate limit) | login | admin:<permission>
SECURITY_INVENTORY: dict[tuple[str, str], str] = {
    ("GET", "/"): "public", ("GET", "/about"): "public", ("GET", "/customers"): "public",
    ("GET", "/partners"): "public", ("GET", "/tenders"): "public", ("GET", "/resources"): "public",
    ("GET", "/resources/corporate-brochure"): "public", ("GET", "/resources/certifications"): "public",
    ("GET", "/privacy-policy"): "public", ("GET", "/services"): "public", ("GET", "/services/{slug}"): "public",
    ("GET", "/products"): "public", ("GET", "/products/{slug}"): "public", ("GET", "/careers"): "public",
    ("GET", "/careers/{slug}"): "public", ("GET", "/news"): "public", ("GET", "/news/{slug}"): "public",
    ("GET", "/leadership"): "public", ("GET", "/leadership/{slug}"): "public",
    ("GET", "/contact"): "public", ("GET", "/contact/thank-you"): "public",
    ("POST", "/contact"): "public-form",
    ("GET", "/sitemap.xml"): "public", ("GET", "/robots.txt"): "public", ("GET", "/site.webmanifest"): "public",
    ("GET", "/healthz"): "public", ("GET", "/favicon.ico"): "public", ("GET", "/.well-known/security.txt"): "public",
    ("GET", "/admin/login"): "login", ("POST", "/admin/login"): "login",
    ("POST", "/admin/logout"): "admin:dashboard",
    ("GET", "/admin/account"): "admin:dashboard", ("POST", "/admin/account/password"): "admin:dashboard",
    ("GET", "/admin/users"): "admin:users", ("GET", "/admin/users/new"): "admin:users",
    ("POST", "/admin/users/new"): "admin:users", ("GET", "/admin/users/{user_id}"): "admin:users",
    ("POST", "/admin/users/{user_id}"): "admin:users", ("GET", "/admin/activity"): "admin:activity",
    ("GET", "/admin"): "admin:dashboard",
    ("GET", "/admin/news"): "admin:news", ("GET", "/admin/news/new"): "admin:news",
    ("GET", "/admin/news/{item_id}"): "admin:news", ("POST", "/admin/news/new"): "admin:news",
    ("POST", "/admin/news/{item_id}"): "admin:news", ("GET", "/admin/news/{item_id}/preview"): "admin:news",
    ("GET", "/admin/careers"): "admin:careers", ("GET", "/admin/careers/new"): "admin:careers",
    ("GET", "/admin/careers/{item_id}"): "admin:careers", ("POST", "/admin/careers/new"): "admin:careers",
    ("POST", "/admin/careers/{item_id}"): "admin:careers", ("GET", "/admin/careers/{item_id}/preview"): "admin:careers",
    ("GET", "/admin/leadership"): "admin:leadership", ("GET", "/admin/leadership/new"): "admin:leadership",
    ("GET", "/admin/leadership/{item_id}"): "admin:leadership", ("POST", "/admin/leadership/new"): "admin:leadership",
    ("POST", "/admin/leadership/{item_id}"): "admin:leadership",
    ("GET", "/admin/leadership/{item_id}/preview"): "admin:leadership",
    ("POST", "/admin/{kind}/{item_id}/trash"): "admin:by-kind",
    ("POST", "/admin/{kind}/{item_id}/restore"): "admin:by-kind",
    ("POST", "/admin/{kind}/{item_id}/delete"): "admin:by-kind",
}
STATIC_MOUNTS = {"/static", "/media"}


def walk(routes, prefix=""):
    for r in routes:
        if isinstance(r, Mount):
            yield "MOUNT", prefix + r.path, r
        elif isinstance(r, (APIRoute, Route)):
            for m in sorted((r.methods or set()) - {"HEAD"}):
                yield m, prefix + r.path, r
        else:
            inner = getattr(r, "router", None) or getattr(r, "original_router", None)
            if inner is not None:
                yield from walk(inner.routes, prefix + (getattr(r, "prefix", "") or ""))


ROUTES = [(m, p, r) for m, p, r in walk(app.routes) if m != "MOUNT"]
ADMIN_ROUTES = [(m, p) for (m, p), pol in SECURITY_INVENTORY.items() if pol.startswith("admin:")]


SLUGS = {"/services/": "testing", "/products/": "i-know", "/careers/": "java-developer",
         "/news/": "ictsi-ai-yard-management", "/leadership/": "jay-pandya"}


def concrete(path: str, kind: str = "careers") -> str:
    for prefix, slug in SLUGS.items():
        if path.startswith(prefix):
            path = path.replace("{slug}", slug)
    return path.replace("{item_id}", "1").replace("{user_id}", "1").replace("{kind}", kind)


def anonymous() -> TestClient:
    return TestClient(app, base_url="http://testserver", follow_redirects=False)


def first_job_id() -> int:
    with session_scope() as db:
        return db.scalar(select(JobRecord.id).order_by(JobRecord.id))


# --------------------------------------------------------------------------- inventory completeness
def test_every_route_is_classified():
    found = {(m, p) for m, p, _ in ROUTES}
    unclassified = found - set(SECURITY_INVENTORY)
    stale = set(SECURITY_INVENTORY) - found
    assert not unclassified, f"New routes need a security policy in SECURITY_INVENTORY: {sorted(unclassified)}"
    assert not stale, f"Inventory lists routes that no longer exist: {sorted(stale)}"
    mounts = {p for m, p, _ in walk(app.routes) if m == "MOUNT"}
    assert mounts == STATIC_MOUNTS


def test_admin_routes_check_sign_in_before_reading_the_body():
    """The auth dependency must come first, so anonymous requests are rejected before parsing."""
    for method, path, route in ROUTES:
        if not path.startswith("/admin") or SECURITY_INVENTORY[(method, path)] == "login":
            continue
        deps = [getattr(d.call, "__qualname__", "") for d in route.dependant.dependencies]
        assert deps and ("require" in deps[0] or "current_admin" in deps[0]), f"{method} {path}: {deps}"


def test_no_api_docs_or_schema_exposed():
    client = anonymous()
    for path in ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"):
        assert client.get(path).status_code == 404


# --------------------------------------------------------------------------- authentication & authorization
@pytest.mark.parametrize("method,path", ADMIN_ROUTES)
def test_admin_routes_reject_anonymous(method, path):
    resp = anonymous().request(method, concrete(path), data={"x": "1"} if method == "POST" else None)
    assert resp.status_code == 303, f"{method} {path} -> {resp.status_code}"
    assert resp.headers["location"].startswith("/admin/login")


def test_hr_is_denied_admin_only_routes(hr_client):
    token = admin_csrf(hr_client)
    for (method, path), policy in SECURITY_INVENTORY.items():
        if policy in ("admin:news", "admin:users", "admin:activity"):
            resp = hr_client.request(method, concrete(path), data={"csrf_token": token} if method == "POST" else None)
            assert resp.status_code == 403, f"HR reached {method} {path}"
    for action in ("trash", "restore", "delete"):
        resp = hr_client.post(f"/admin/news/1/{action}", data={"csrf_token": token})
        assert resp.status_code == 403, f"HR reached news {action}"


@pytest.mark.parametrize("method,path", [r for r in ADMIN_ROUTES if r[0] == "POST" and r[1] != "/admin/logout"])
def test_admin_posts_require_csrf(admin_client, method, path):
    jid = first_job_id()
    target = concrete(path).replace("/1", f"/{jid}") if "{" in path else concrete(path)
    before = admin_client.get("/admin/careers").text.count("Java Developer")
    resp = admin_client.post(target, data={"title": "Changed", "action": "publish"})
    assert resp.status_code == 400 and "This form expired" in html.unescape(resp.text), f"{method} {path}"
    assert admin_client.get("/admin/careers").text.count("Java Developer") == before


def test_logout_requires_csrf(admin_client):
    assert admin_client.post("/admin/logout").status_code == 400
    assert admin_client.get("/admin").status_code == 200, "a forged logout must not end the session"


# --------------------------------------------------------------------------- input handling
XSS = '<script>alert("x")</script><img src=x onerror=alert(1)>'


def test_stored_xss_is_escaped_on_public_pages(admin_client):
    token = admin_csrf(admin_client)
    resp = admin_client.post("/admin/careers/new", data={
        "csrf_token": token, "action": "publish", "title": f"Engineer {XSS}", "slug": "xss-test",
        "summary": f"Summary long enough to pass validation {XSS}", "vacancy_status": "open",
        "skills": XSS, "responsibilities": XSS})
    assert resp.status_code == 303
    page = anonymous().get("/careers/xss-test").text
    # The payload may appear only in escaped form (text), never as live markup.
    assert "<script>alert" not in page and "<img src=x" not in page
    assert "&lt;script&gt;" in page
    admin_list = admin_client.get("/admin/careers?q=" + "%3Cscript%3E").text
    assert "<script>alert" not in admin_list


def test_reflected_input_is_escaped(client):
    page = client.get("/contact?subject=%3Cscript%3E&interest=%22%3E%3Cscript%3E").text
    assert "<script>alert" not in page and '"><script>' not in page
    token = csrf_from(page)
    resp = client.post("/contact", data={"csrf_token": token, "full_name": XSS, "email": "bad",
                                         "company": XSS, "subject": "general", "message": XSS})
    assert resp.status_code == 422
    assert "<script>alert" not in resp.text


@pytest.mark.parametrize("q", ["' OR 1=1 --", "%_%", "\\'; DROP TABLE jobs; --", "a" * 500])
def test_search_handles_hostile_input(admin_client, q):
    resp = admin_client.get("/admin/careers", params={"q": q})
    assert resp.status_code == 200
    assert admin_client.get("/admin/careers").text.count("Java Developer") >= 1


@pytest.mark.parametrize("path", ["/products/..%2f..%2fapp%2fconfig.py", "/news/%00", "/careers/%2e%2e",
                                  "/services/%3Cscript%3E", "/admin/users/not-a-number"])
def test_hostile_path_parameters(admin_client, path):
    assert admin_client.get(path).status_code in (404, 422)


@pytest.mark.parametrize("path", ["/static/../app/config.py", "/static/..%2f..%2fapp%2fconfig.py",
                                  "/static/%2e%2e/%2e%2e/.env", "/media/../igo.db", "/media/..%2f..%2f.env"])
def test_path_traversal_blocked(client, path):
    assert client.get(path).status_code == 404


def test_contact_form_rejects_file_uploads(client):
    token = csrf_from(client.get("/contact").text)
    resp = client.post("/contact", data={"csrf_token": token}, files={"f": ("a.txt", b"hello", "text/plain")})
    assert resp.status_code == 400


def test_admin_forms_reject_unexpected_files(admin_client):
    token = admin_csrf(admin_client)
    resp = admin_client.post("/admin/careers/new", data={"csrf_token": token},
                             files={"evil": ("x.php", b"<?php system($_GET['c']); ?>", "application/x-php")})
    assert resp.status_code == 400


# --------------------------------------------------------------------------- resource limits
@pytest.mark.parametrize("path", ["/contact", "/admin/login", "/admin/careers/new"])
def test_oversized_bodies_rejected(client, path):
    resp = client.post(path, content=b"a=" + b"x" * (1024 * 1024),
                       headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert resp.status_code == 413


def test_oversized_chunked_body_rejected(client):
    def chunks():
        for _ in range(100):
            yield b"x" * 4096

    resp = client.post("/contact", content=chunks(), headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert resp.status_code == 413


def test_upload_route_allows_images_but_not_unbounded(admin_client):
    big = b"x" * (get_settings().upload_max_bytes + 2 * 1024 * 1024)
    resp = admin_client.post("/admin/news/new", files={"cover_image": ("c.png", big, "image/png")},
                             data={"csrf_token": admin_csrf(admin_client)})
    assert resp.status_code == 413


# --------------------------------------------------------------------------- redirects
@pytest.mark.parametrize("legacy", ["/", "/admin/login", "/ADMIN/LOGIN", "/admin", "/contact", "/Contact",
                                    "/about", "/sitemap.xml", "/robots.txt", "/static/css/style.css",
                                    "/media/x.webp", "/news/ictsi-ai-yard-management", "/healthz"])
def test_editors_cannot_hijack_real_pages(hr_client, legacy):
    resp = hr_client.post("/admin/careers/new", data={
        "csrf_token": admin_csrf(hr_client), "action": "publish", "title": "Hijack attempt",
        "summary": "A vacancy that tries to redirect a protected page.", "legacy_urls": legacy})
    assert resp.status_code == 422 and "can't be used as an old address" in html.unescape(resp.text)


def test_redirect_map_ignores_protected_paths_even_if_stored(client):
    """Defence in depth: data inserted directly into the database can't hijack pages either."""
    with session_scope() as db:
        job = db.scalar(select(JobRecord).where(JobRecord.slug == "java-developer"))
        job.legacy_urls = [*job.legacy_urls, "/admin/login", "/", "/About", "/contact"]
        bump_content_version(db)
    get_repository().invalidate()
    assert client.get("/admin/login").status_code == 200
    assert client.get("/").status_code == 200
    assert client.get("/about").status_code == 200
    assert client.get("/contact").status_code == 200
    assert client.get("/JAVA.html").headers["location"] == "/careers/java-developer"


@pytest.mark.parametrize("path,expected", [("//evil.example/", "/evil.example"), ("/admin/", "/admin"),
                                           ("/\\evil.example/", None)])
def test_no_open_redirects(client, path, expected):
    resp = client.get(path)
    if resp.status_code == 301:
        loc = resp.headers["location"]
        assert loc.startswith("/") and not loc.startswith("//") and "\\" not in loc
        if expected:
            assert loc == expected


# --------------------------------------------------------------------------- headers, CORS, methods
PUBLIC_GETS = [p for (m, p), pol in SECURITY_INVENTORY.items() if m == "GET" and pol in ("public", "login")]


@pytest.mark.parametrize("path", PUBLIC_GETS)
def test_security_headers_on_every_public_route(client, path):
    resp = client.get(concrete(path))
    assert resp.status_code in (200, 301), path
    h = resp.headers
    assert h["x-content-type-options"] == "nosniff"
    assert h["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in h["content-security-policy"]
    assert "unsafe-eval" not in h["content-security-policy"]
    assert h["referrer-policy"] and h["permissions-policy"]
    assert "access-control-allow-origin" not in h


def test_security_headers_on_admin_pages(admin_client):
    for path in ("/admin", "/admin/careers", "/admin/users", "/admin/activity", "/admin/account"):
        h = admin_client.get(path).headers
        assert h["cache-control"] == "no-store, no-transform"
        assert h["referrer-policy"] == "same-origin"
        assert "noindex" in h["x-robots-tag"] and "content-security-policy" in h


def test_no_cors(client):
    pre = client.options("/contact", headers={"Origin": "https://evil.example",
                                              "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in pre.headers
    get = client.get("/healthz", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in get.headers


@pytest.mark.parametrize("method", ["PUT", "PATCH", "DELETE", "TRACE"])
def test_unexpected_methods_rejected(client, method):
    for path in ("/", "/contact", "/admin/login", "/admin/careers/new"):
        assert client.request(method, path).status_code == 405, f"{method} {path}"


def test_error_pages_do_not_leak_details_and_keep_headers():
    def boom():
        raise RuntimeError("secret internal detail: db password")

    app.add_api_route("/__boom", boom)
    try:
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get("/__boom")
        assert resp.status_code == 500
        assert "secret internal detail" not in resp.text and "Traceback" not in resp.text
        assert "Something went wrong" in resp.text
        assert resp.headers["x-content-type-options"] == "nosniff"
        assert "content-security-policy" in resp.headers
    finally:
        app.router.routes[:] = [r for r in app.router.routes if getattr(r, "path", None) != "/__boom"]


# --------------------------------------------------------------------------- production configuration
def test_production_defaults():
    s = Settings(environment="production", secret_key="x" * 40, email_backend="smtp", smtp_host="smtp.example.com",
                 database_url="postgresql://igo:pw@db/igo")
    assert s.allowed_hosts == ["igosolutions.eu", "www.igosolutions.eu", "localhost", "127.0.0.1"]
    assert s.hsts_enabled and s.indexable and not s.show_content_placeholders and not s.debug
    assert not s.auto_migrate


def test_trusted_host_rejects_unknown_hosts():
    allowed = Settings(environment="production", secret_key="x" * 40, email_backend="smtp",
                       smtp_host="smtp.example.com", database_url="postgresql://igo:pw@db/igo").allowed_hosts
    mini = Starlette(routes=[Route("/", lambda r: PlainTextResponse("ok"))])
    mini.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed)
    c = TestClient(mini)
    assert c.get("/", headers={"Host": "evil.example"}).status_code == 400
    assert c.get("/", headers={"Host": "igosolutions.eu"}).status_code == 200
    assert c.get("/", headers={"Host": "127.0.0.1:8000"}).status_code == 200
    # the real app wires the middleware with these settings
    assert any(m.cls is TrustedHostMiddleware for m in app.user_middleware)


def test_production_cookies_are_secure(admin_user, monkeypatch):
    monkeypatch.setattr(get_settings(), "environment", "production")
    client = TestClient(app, base_url="https://testserver", follow_redirects=False)  # Secure cookies need HTTPS
    token = csrf_from(client.get("/admin/login").text)
    resp = client.post("/admin/login", data={"csrf_token": token, "email": admin_user["email"],
                                             "password": admin_user["password"], "next": "/admin"})
    cookies = resp.headers.get_list("set-cookie")
    session = [c for c in cookies if c.startswith("igo_admin=")][0]
    assert "Secure" in session and "HttpOnly" in session and "SameSite=strict" in session
    contact = client.get("/contact").headers.get_list("set-cookie")
    assert any("Secure" in c for c in contact if c.startswith("igo_csrf="))


def test_healthz_reveals_nothing_in_production(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "environment", "production")
    data = client.get("/healthz").json()
    assert data == {"status": "ok", "database": "ok"}


def test_security_txt(client):
    body = client.get("/.well-known/security.txt").text
    assert re.search(r"^Contact: mailto:", body, re.M) and re.search(r"^Expires: \d{4}-", body, re.M)
