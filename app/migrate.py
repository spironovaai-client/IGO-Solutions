"""Run Alembic migrations programmatically (used by the CLI and dev auto-migrate)."""

from __future__ import annotations

from alembic import command
from alembic.config import Config

from app.config import PROJECT_DIR, get_settings
from app.db import normalize_url


def run_migrations(database_url: str | None = None) -> None:
    cfg = Config(str(PROJECT_DIR / "alembic.ini"))
    cfg.attributes["database_url"] = normalize_url(database_url or get_settings().database_url)
    cfg.attributes["configure_logger"] = False
    command.upgrade(cfg, "head")
