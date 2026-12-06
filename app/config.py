"""Application settings, loaded from environment variables (and an optional .env file)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent
# Vercel Functions accept at most 4.5 MB per request; leave room for the other form fields.
VERCEL_UPLOAD_MAX_BYTES = 3_670_016  # 3.5 MiB


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    # --- Core -----------------------------------------------------------------
    environment: Literal["development", "test", "staging", "production"] = "development"
    debug: bool = False
    site_url: str = "https://igosolutions.eu"
    secret_key: SecretStr = SecretStr("dev-insecure-change-me-0123456789abcdef")

    # Show clearly marked "content pending" blocks for information that still needs
    # client input. Defaults on outside production so reviewers see every gap.
    show_content_placeholders: bool | None = None

    # --- Contact form ----------------------------------------------------------
    email_backend: Literal["console", "smtp", "disabled"] = "console"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_security: Literal["starttls", "ssl", "none"] = "starttls"
    smtp_timeout_seconds: float = 15.0
    mail_from: str = "IGO Solutions Website <no-reply@igosolutions.eu>"
    mail_to: str = "info@igosolutions.eu"
    contact_rate_limit: int = Field(5, description="Submissions allowed per IP per window")
    contact_rate_window_seconds: int = 600
    contact_min_fill_seconds: float = 3.0
    contact_token_max_age_seconds: int = 2 * 60 * 60

    # --- Database & admin --------------------------------------------------------
    # SQLite needs no setup for local development; production must use PostgreSQL.
    database_url: str = f"sqlite:///{PROJECT_DIR / 'var' / 'igo.db'}"
    media_dir: Path = PROJECT_DIR / "var" / "media"
    # Uploaded images live on disk, in Vercel Blob, or in Cloudflare R2.
    media_storage: Literal["local", "blob", "r2"] | None = None
    # Default: 8 MB; 3.5 MB on Vercel, whose functions accept at most 4.5 MB per request.
    upload_max_bytes: int | None = None
    admin_session_idle_minutes: int = 30
    admin_session_max_hours: int = 12
    admin_max_failed_logins: int = 5
    admin_lockout_minutes: int = 15
    # Apply migrations + import starter content at start-up (default: on outside production;
    # in production the container entrypoint runs `python -m app.cli init-db`).
    auto_migrate: bool | None = None

    # --- Proxy / security ------------------------------------------------------
    hsts_enabled: bool | None = None
    # Host headers the app accepts (JSON list in env, e.g. ["igosolutions.eu","www.igosolutions.eu"]).
    # Default: any host outside production; the SITE_URL host (+ www, localhost) in production.
    allowed_hosts: list[str] | None = None
    # Request header holding the visitor's IP, for platforms that set it and strip any
    # client-supplied copy (Vercel: x-real-ip). Empty: use the connection address, which
    # Uvicorn's --proxy-headers takes from Nginx. Default: x-real-ip on Vercel.
    client_ip_header: str | None = None
    # Rate limits for the contact form and sign-in: "memory" (per process) or "database"
    # (shared by every instance, needed on serverless hosting). Default: database on Vercel.
    rate_limit_backend: Literal["memory", "database"] | None = None

    # --- Hosting platform (set automatically by Vercel; never set these yourself) ------
    vercel: bool = False
    vercel_url: str = ""
    vercel_branch_url: str = ""
    vercel_project_production_url: str = ""

    @field_validator("site_url")
    @classmethod
    def _strip_trailing_slash(cls, v: str) -> str:
        return v.rstrip("/")

    @model_validator(mode="after")
    def _apply_environment_defaults(self) -> "Settings":
        prod = self.environment == "production"
        if self.show_content_placeholders is None:
            self.show_content_placeholders = not prod
        if self.hsts_enabled is None:
            self.hsts_enabled = prod
        if self.auto_migrate is None:
            # On Vercel the build step runs `python -m app.cli init-db` instead.
            self.auto_migrate = not prod and not self.vercel
        if self.media_storage is None:
            self.media_storage = "blob" if self.vercel else "local"
        if self.rate_limit_backend is None:
            self.rate_limit_backend = "database" if self.vercel else "memory"
        if self.client_ip_header is None:
            self.client_ip_header = "x-real-ip" if self.vercel else ""
        if self.upload_max_bytes is None:
            self.upload_max_bytes = VERCEL_UPLOAD_MAX_BYTES if self.vercel else 8 * 1024 * 1024
        if self.allowed_hosts is None:
            from urllib.parse import urlparse
            host = urlparse(self.site_url).hostname or "localhost"
            bare = host[4:] if host.startswith("www.") else host
            platform_hosts = [h for h in (self.vercel_project_production_url, self.vercel_url,
                                          self.vercel_branch_url) if h]
            self.allowed_hosts = ([bare, f"www.{bare}", "localhost", "127.0.0.1", *platform_hosts]
                                  if prod else ["*"])
        if self.vercel:
            if not self.database_url.startswith(("postgres://", "postgresql")):
                raise ValueError("On Vercel, DATABASE_URL must point to PostgreSQL (for example Neon): "
                                 "the file system is read-only, so SQLite cannot be used")
            if self.email_backend == "console":
                raise ValueError("On Vercel, EMAIL_BACKEND must be 'smtp' (or 'disabled' until SMTP details "
                                 "are available): the console backend writes to the read-only disk")
            if self.media_storage != "blob":
                raise ValueError("On Vercel, MEDIA_STORAGE must be 'blob': uploaded files can't be kept on disk")
            if self.upload_max_bytes > VERCEL_UPLOAD_MAX_BYTES:
                raise ValueError("On Vercel, UPLOAD_MAX_BYTES can be at most 3.5 MB "
                                 "(Vercel accepts at most 4.5 MB per request)")
        if prod:
            if self.debug:
                raise ValueError("DEBUG must be false in production")
            if self.secret_key.get_secret_value().startswith("dev-insecure") or len(
                self.secret_key.get_secret_value()
            ) < 32:
                raise ValueError("Set a strong SECRET_KEY (32+ chars) in production")
            if self.email_backend == "console":
                raise ValueError("EMAIL_BACKEND=console is not allowed in production")
            if not self.database_url.startswith(("postgres://", "postgresql")):
                raise ValueError("DATABASE_URL must point to PostgreSQL in production")
        return self

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def indexable(self) -> bool:
        """Only the production site may be indexed by search engines."""
        return self.is_production


@lru_cache
def get_settings() -> Settings:
    return Settings()
