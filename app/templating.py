"""Jinja2 environment: template globals, filters and cache-busted static URLs."""

from __future__ import annotations

import datetime as dt
import hashlib
from functools import lru_cache

from fastapi.templating import Jinja2Templates
from markupsafe import Markup, escape

from app.config import APP_DIR, get_settings

STATIC_DIR = APP_DIR / "static"
templates = Jinja2Templates(directory=str(APP_DIR / "templates"))
env = templates.env
env.trim_blocks = True
env.lstrip_blocks = True


@lru_cache(maxsize=512)
def _file_hash(rel_path: str, mtime: float) -> str:
    return hashlib.sha256((STATIC_DIR / rel_path).read_bytes()).hexdigest()[:10]


def static_url(rel_path: str) -> str:
    """`/static/<path>?v=<content hash>` so assets can be cached for a year."""
    path = STATIC_DIR / rel_path
    try:
        version = _file_hash(rel_path, path.stat().st_mtime)
    except FileNotFoundError:
        return f"/static/{rel_path}"
    return f"/static/{rel_path}?v={version}"


def icon(name: str, cls: str = "", label: str | None = None) -> Markup:
    """Inline reference to the Bootstrap Icons sprite."""
    sprite = static_url("icons/sprite.svg")
    a11y = f'role="img" aria-label="{escape(label)}"' if label else 'aria-hidden="true" focusable="false"'
    return Markup(
        f'<svg class="bi {escape(cls)}" width="1em" height="1em" {a11y}>'
        f'<use href="{sprite}#{escape(name)}"></use></svg>'
    )


def format_date(value: dt.date | None, precision: str = "day") -> str:
    if value is None or precision == "unknown":
        return "Date to be confirmed"
    if precision == "month":
        return value.strftime("%B %Y")
    return f"{value.day} {value:%B %Y}"


def format_datetime(value: dt.datetime | None) -> str:
    if value is None:
        return "—"
    return value.astimezone(dt.UTC).strftime("%d %b %Y, %H:%M UTC")


def initials(name: str) -> str:
    parts = [p for p in name.replace(".", " ").split() if p]
    return (parts[0][0] + (parts[-1][0] if len(parts) > 1 else "")).upper()


def number(value: float, decimals: int = 0) -> str:
    return f"{value:,.{decimals}f}"


env.globals.update(
    static_url=static_url,
    icon=icon,
    settings=get_settings(),
    current_year=lambda: dt.date.today().year,
)
env.filters.update(format_date=format_date, format_datetime=format_datetime, initials=initials, number=number)
