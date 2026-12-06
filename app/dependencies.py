"""Shared request-level helpers: rendering, content access, form protection."""

from __future__ import annotations

from functools import lru_cache

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse

from app.config import get_settings
from app.security import CsrfTokens, RateLimiter
from app.seo import PageMeta, organization_ld, website_ld
from app.services.content_loader import ContentRepository, get_repository
from app.services.email_service import EmailService
from app.services.rate_limit import DatabaseRateLimiter, make_rate_limiter
from app.templating import templates


def repo() -> ContentRepository:
    return get_repository()


@lru_cache
def csrf() -> CsrfTokens:
    return CsrfTokens(get_settings().secret_key.get_secret_value())


@lru_cache
def contact_rate_limiter() -> RateLimiter | DatabaseRateLimiter:
    s = get_settings()
    return make_rate_limiter("contact", s.contact_rate_limit, s.contact_rate_window_seconds)


@lru_cache
def email_service() -> EmailService:
    return EmailService(get_settings())


def client_ip(request: Request) -> str:
    # On Vercel the platform sets x-real-ip itself and overwrites any value the client sent
    # (CLIENT_IP_HEADER). On a server, Uvicorn runs with --proxy-headers behind Nginx, which
    # sets X-Forwarded-For from Cloudflare's CF-Connecting-IP, so request.client is the visitor.
    header = get_settings().client_ip_header
    if header:
        value = request.headers.get(header, "").split(",")[0].strip()
        if value:
            return value[:64]
    return request.client.host if request.client else "unknown"


def not_found() -> HTTPException:
    return HTTPException(status_code=404)


def render(request: Request, template: str, meta: PageMeta, status_code: int = 200,
           **context) -> HTMLResponse:
    content = get_repository()
    site = content.pages.site
    if meta.path == "/":
        meta.json_ld = [organization_ld(site), website_ld(site), *meta.json_ld]
    ctx = {
        "meta": meta,
        "site": site,
        "nav_services": content.services.published(),
        "nav_products": content.products.published(),
        "csp_nonce": getattr(request.state, "csp_nonce", ""),
        "show_placeholders": get_settings().show_content_placeholders,
        **context,
    }
    return templates.TemplateResponse(request, template, ctx, status_code=status_code)
