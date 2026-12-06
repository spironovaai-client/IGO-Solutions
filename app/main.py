"""FastAPI application factory for the IGO Solutions website."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import admin
from app.admin.auth import AdminCsrfError, AdminForbidden, AdminLoginRequired
from app.config import get_settings
from app.db import init_engine
from app.dependencies import render
from app.redirects import LegacyRedirectMiddleware, RedirectTable, register_app_paths
from app.routers import careers, contact, leadership, news, pages, products, services, system
from app.security import (
    BodySizeLimitMiddleware, SecurityHeadersMiddleware, SelectiveGZipMiddleware, apply_security_headers,
)
from app.seo import PageMeta
from app.services.content_loader import get_repository, init_repository
from app.templating import STATIC_DIR

log = logging.getLogger("igo")


class MediaFiles(StaticFiles):
    """Uploaded images: random immutable file names, so cache them for a year."""

    async def get_response(self, path: str, scope):  # type: ignore[override]
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


class CachedStaticFiles(StaticFiles):
    """Static files with long-lived caching for versioned (?v=hash) URLs.

    s-maxage lets a CDN in front of the app (Vercel's, or Cloudflare) keep a copy near
    visitors. Vercel starts a fresh CDN cache with every deployment.
    """

    async def get_response(self, path: str, scope):  # type: ignore[override]
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            versioned = b"v=" in scope.get("query_string", b"")
            response.headers["Cache-Control"] = (
                "public, max-age=31536000, s-maxage=31536000, immutable" if versioned
                else "public, max-age=3600, s-maxage=3600"
            )
        return response


def create_app() -> FastAPI:
    settings = get_settings()
    logging.basicConfig(level=logging.DEBUG if settings.debug else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    init_engine(settings.database_url)
    if settings.auto_migrate:
        _prepare_database()
    init_repository(auto_reload=not settings.is_production)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        report = get_repository().report
        log.info("content loaded: %d error(s), %d warning(s)", len(report.errors), len(report.warnings))
        yield

    app = FastAPI(
        title="IGO Solutions website",
        debug=settings.debug,
        docs_url=None, redoc_url=None, openapi_url=None,  # no public API surface
        lifespan=lifespan,
    )

    # Middleware (last added runs first):
    #   trusted host -> gzip (public pages only) -> security headers -> body-size limit -> redirects -> app
    app.add_middleware(LegacyRedirectMiddleware, table=RedirectTable(get_repository))
    app.add_middleware(BodySizeLimitMiddleware, upload_limit=settings.upload_max_bytes + 512 * 1024)
    app.add_middleware(SecurityHeadersMiddleware, settings=settings)
    app.add_middleware(SelectiveGZipMiddleware, minimum_size=1024)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)

    app.mount("/static", CachedStaticFiles(directory=STATIC_DIR), name="static")
    if settings.media_storage == "local":  # External storage is served by the hosting platform.
        settings.media_dir.mkdir(parents=True, exist_ok=True)
        app.mount("/media", MediaFiles(directory=settings.media_dir), name="media")
    for router in (pages.router, services.router, products.router, careers.router,
                   news.router, leadership.router, contact.router, system.router, *admin.routers):
        app.include_router(router)

    register_app_paths(_fixed_paths(app.routes))

    @app.exception_handler(AdminLoginRequired)
    async def admin_login_required(request: Request, exc: AdminLoginRequired):
        from urllib.parse import quote
        return RedirectResponse(f"/admin/login?next={quote(exc.next_path)}", status_code=303)

    @app.exception_handler(AdminForbidden)
    async def admin_forbidden(request: Request, exc: AdminForbidden):
        return _admin_error(request, 403, "You don't have access to this page",
                            "Your account doesn't include this section. Ask an administrator if you need it.")

    @app.exception_handler(AdminCsrfError)
    async def admin_csrf(request: Request, exc: AdminCsrfError):
        return _admin_error(request, 400, "This form expired",
                            "For your security the form could not be submitted. Go back, reload the page and try again.")

    @app.get("/favicon.ico", include_in_schema=False)
    async def favicon():
        from fastapi.responses import FileResponse
        return FileResponse(STATIC_DIR / "images/branding/favicon.ico",
                            headers={"Cache-Control": "public, max-age=604800"})

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        if exc.status_code == 404:
            return _error_page(request, 404)
        if exc.status_code == 405:
            return PlainTextResponse("Method not allowed", status_code=405,
                                     headers=getattr(exc, "headers", None))
        return PlainTextResponse(str(exc.detail), status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def server_error(request: Request, exc: Exception):
        log.exception("unhandled error on %s %s", request.method, request.url.path)
        return _error_page(request, 500)

    return app


def _fixed_paths(routes, prefix: str = "") -> set[str]:
    """Every parameter-free route path (e.g. /about, /sitemap.xml), including included routers."""
    paths: set[str] = set()
    for r in routes:
        inner = getattr(r, "router", None) or getattr(r, "original_router", None)
        path = getattr(r, "path", None)
        if path is not None and "{" not in path:
            paths.add(prefix + path)
        elif path is None and inner is not None:
            paths |= _fixed_paths(inner.routes, prefix + (getattr(r, "prefix", "") or ""))
    return paths


def _prepare_database() -> None:
    from app.db import session_scope
    from app.migrate import run_migrations
    from app.services.db_content import seed_if_empty
    try:
        run_migrations()
        with session_scope() as session:
            seed_if_empty(session)
    except Exception:  # noqa: BLE001 - the site can still serve JSON content
        log.exception("database preparation failed")


def _admin_error(request: Request, status: int, title: str, message: str) -> HTMLResponse:
    from app.admin.common import admin_render
    ctx = getattr(request.state, "admin", None)
    return admin_render(request, "error.html", ctx, title=title, message=message, status_code=status)


def _error_page(request: Request, status: int) -> HTMLResponse:
    title = "Page not found" if status == 404 else "Something went wrong"
    meta = PageMeta(title=title, description="IGO Solutions provides technology-led consulting, "
                    "software and operational solutions for ports, shipping and logistics.",
                    path=request.url.path, noindex=True)
    try:
        response = render(request, f"{status}.html", meta, status_code=status)
        if status == 500:  # 500s are sent by Starlette's outermost middleware, bypassing ours
            apply_security_headers(response.headers, get_settings(), getattr(request.state, "csp_nonce", ""),
                                   is_admin=request.url.path.startswith("/admin"))
        return response
    except Exception:  # noqa: BLE001 – never fail while rendering an error page
        log.exception("error page rendering failed")
        return HTMLResponse(f"<h1>{title}</h1><p><a href='/'>Return to the homepage</a></p>",
                            status_code=status)


app = create_app()
