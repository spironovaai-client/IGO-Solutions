"""Admin rendering helpers, flash messages and the audit trail."""

from __future__ import annotations

import base64
import json
from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.admin.auth import AdminContext
from app.config import get_settings
from app.dependencies import client_ip
from app.models import AuditLog
from app.services.content_loader import get_repository
from app.templating import templates

FLASH_COOKIE = "igo_flash"


# --------------------------------------------------------------------------- flash
def _encode(messages: list[dict]) -> str:
    return base64.urlsafe_b64encode(json.dumps(messages).encode()).decode()


def read_flashes(request: Request) -> list[dict]:
    raw = request.cookies.get(FLASH_COOKIE)
    if not raw:
        return []
    try:
        data = json.loads(base64.urlsafe_b64decode(raw.encode()))
        return [m for m in data if isinstance(m, dict) and {"kind", "text"} <= m.keys()][:5]
    except (ValueError, TypeError):
        return []


def redirect(url: str, message: str | None = None, kind: str = "success") -> RedirectResponse:
    resp = RedirectResponse(url, status_code=303)
    if message:
        resp.set_cookie(FLASH_COOKIE, _encode([{"kind": kind, "text": message}]), max_age=60,
                        path="/admin", httponly=True, samesite="strict", secure=get_settings().is_production)
    return resp


# --------------------------------------------------------------------------- render
def admin_render(request: Request, template: str, ctx: AdminContext | None, *, title: str,
                 status_code: int = 200, **context: Any) -> HTMLResponse:
    flashes = read_flashes(request)
    resp = templates.TemplateResponse(request, f"admin/{template}", {
        "admin": ctx,
        "user": ctx.user if ctx else None,
        "csrf_token": ctx.csrf_token if ctx else context.pop("csrf_token", ""),
        "page_title": title,
        "flashes": flashes,
        "csp_nonce": getattr(request.state, "csp_nonce", ""),
        "site": get_repository().pages.site,
        "nav": context.pop("nav", ""),
        "upload_limit_mb": f"{get_settings().upload_max_bytes / (1024 * 1024):.1f}".removesuffix(".0"),
        **context,
    }, status_code=status_code)
    if flashes:
        resp.delete_cookie(FLASH_COOKIE, path="/admin")
    resp.headers["Cache-Control"] = "no-store"
    return resp


# --------------------------------------------------------------------------- audit
def audit(db: Session, request: Request, ctx: AdminContext | None, action: str, summary: str,
          entity_type: str | None = None, entity_id: int | None = None, details: dict | None = None,
          email: str | None = None) -> None:
    db.add(AuditLog(
        user_id=ctx.user.id if ctx else None,
        user_email=(ctx.user.email if ctx else (email or ""))[:254],
        action=action, entity_type=entity_type, entity_id=entity_id,
        summary=summary[:300], ip=client_ip(request)[:64], details=details,
    ))


def content_changed() -> None:
    """Make the public site pick up a committed content change immediately."""
    get_repository().invalidate()
