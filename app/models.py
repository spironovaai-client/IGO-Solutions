"""Database tables: admin users and sessions, news, careers, leadership, media, audit log."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Date, ForeignKey, Index, Integer, String, Text, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship, synonym

from app.db import Base, JSONType, UTCDateTime, utcnow

ROLES = {"admin": "Administrator", "hr": "HR"}
PUBLISH_STATES = ("draft", "published")
LEADER_TEAMS = {"founders": "Founders", "leadership": "Leadership team"}


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(20))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(default=True)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    password_changed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    @property
    def role_label(self) -> str:
        return ROLES.get(self.role, self.role)


class AdminSession(Base):
    __tablename__ = "admin_sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # sha256 of the cookie token
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    ip: Mapped[str] = mapped_column(String(64), default="")
    user_agent: Mapped[str] = mapped_column(String(255), default="")

    user: Mapped[User] = relationship(lazy="joined")


class MediaFile(Base):
    __tablename__ = "media"

    id: Mapped[int] = mapped_column(primary_key=True)
    file_name: Mapped[str] = mapped_column(String(100), unique=True)   # large WebP (max 1600px)
    small_name: Mapped[str] = mapped_column(String(100))               # 800px WebP
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    size_bytes: Mapped[int] = mapped_column(Integer)
    original_name: Mapped[str] = mapped_column(String(255), default="")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    # Full URLs when the files live in external storage (Vercel Blob); empty for files
    # in MEDIA_DIR, which are served at /media/<name>.
    url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    small_url: Mapped[str | None] = mapped_column(String(500), nullable=True)

    @property
    def public_url(self) -> str:
        return self.url or f"/media/{self.file_name}"

    @property
    def public_small_url(self) -> str:
        return self.small_url or f"/media/{self.small_name}"


class RateLimitHit(Base):
    """One rate-limited attempt (contact form, sign-in). The key is a keyed hash of the IP."""

    __tablename__ = "rate_limit_hits"
    __table_args__ = (Index("ix_rate_limit_hits_lookup", "bucket", "key", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    bucket: Mapped[str] = mapped_column(String(40))
    key: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ContentMixin(TimestampMixin):
    """Fields shared by admin-managed content."""

    slug: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(12), default="draft")  # draft | published
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True, index=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    seo_title: Mapped[str | None] = mapped_column(String(120), nullable=True)
    seo_description: Mapped[str | None] = mapped_column(String(170), nullable=True)
    legacy_urls: Mapped[list] = mapped_column(JSONType, default=list)
    sources: Mapped[list] = mapped_column(JSONType, default=list)
    pending: Mapped[list] = mapped_column(JSONType, default=list)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    @property
    def is_published(self) -> bool:
        return self.status == "published" and self.deleted_at is None

    @property
    def state_label(self) -> str:
        if self.deleted_at:
            return "In trash"
        return "Published" if self.status == "published" else "Draft"


class NewsRecord(ContentMixin, Base):
    __tablename__ = "news_articles"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(40), default="Company news")
    article_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    date_precision: Mapped[str] = mapped_column(String(10), default="day")
    summary: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)              # paragraphs separated by blank lines
    topics: Mapped[list] = mapped_column(JSONType, default=list)
    modules: Mapped[list] = mapped_column(JSONType, default=list)
    related_products: Mapped[list] = mapped_column(JSONType, default=list)
    related_news: Mapped[list] = mapped_column(JSONType, default=list)
    rights_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    cover_image_id: Mapped[int | None] = mapped_column(ForeignKey("media.id", ondelete="SET NULL"), nullable=True)
    cover_alt: Mapped[str | None] = mapped_column(String(200), nullable=True)

    cover_image: Mapped[MediaFile | None] = relationship(lazy="joined")


class JobRecord(ContentMixin, Base):
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(160))
    summary: Mapped[str] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(String(120), nullable=True)
    employment_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    experience: Mapped[str | None] = mapped_column(String(60), nullable=True)
    skills: Mapped[list] = mapped_column(JSONType, default=list)
    skills_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    responsibilities: Mapped[list] = mapped_column(JSONType, default=list)
    vacancy_status: Mapped[str] = mapped_column(String(12), default="unverified")  # open|closed|unverified
    closing_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    @property
    def vacancy_label(self) -> str:
        return {"open": "Open", "closed": "Closed"}.get(self.vacancy_status, "To be confirmed")


class LeaderRecord(ContentMixin, Base):
    """A leadership profile (About and /leadership pages). Managed by Admin and HR."""

    __tablename__ = "leaders"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(120))
    team: Mapped[str] = mapped_column(String(20), default="leadership")   # founders | leadership
    summary: Mapped[str] = mapped_column(Text)        # one or two sentences for cards
    bio: Mapped[str] = mapped_column(Text)            # paragraphs separated by blank lines
    focus_areas: Mapped[list] = mapped_column(JSONType, default=list)
    projects: Mapped[list] = mapped_column(JSONType, default=list)        # terminal and automation programmes
    previous_roles: Mapped[list] = mapped_column(JSONType, default=list)
    education: Mapped[list] = mapped_column(JSONType, default=list)
    recognition: Mapped[list] = mapped_column(JSONType, default=list)
    linkedin_url: Mapped[str | None] = mapped_column(String(300), nullable=True)
    # Photo: an uploaded image (photo_id), or a portrait bundled with the site (photo_static,
    # e.g. "images/leadership/jay-pandya"). An upload takes precedence.
    photo_id: Mapped[int | None] = mapped_column(ForeignKey("media.id", ondelete="SET NULL"), nullable=True)
    photo_static: Mapped[str | None] = mapped_column(String(200), nullable=True)
    photo_alt: Mapped[str | None] = mapped_column(String(200), nullable=True)
    photo_x: Mapped[int] = mapped_column(Integer, default=50)      # framing: horizontal position, %
    photo_y: Mapped[int] = mapped_column(Integer, default=30)      # framing: vertical position, %
    photo_zoom: Mapped[int] = mapped_column(Integer, default=100)  # framing: zoom, %

    photo: Mapped[MediaFile | None] = relationship(lazy="joined")

    # The shared admin helpers (search, trash, activity messages) refer to `title`.
    title = synonym("name")

    @property
    def team_label(self) -> str:
        return LEADER_TEAMS.get(self.team, self.team)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    user_email: Mapped[str] = mapped_column(String(254), default="")
    action: Mapped[str] = mapped_column(String(40))
    entity_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    summary: Mapped[str] = mapped_column(String(300), default="")
    ip: Mapped[str] = mapped_column(String(64), default="")
    details: Mapped[dict | None] = mapped_column(JSONType, nullable=True)


class ContentState(Base):
    """Single row whose version increases on every content change (cache invalidation)."""

    __tablename__ = "content_state"

    id: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(Integer, default=1)


def bump_content_version(db: Session) -> None:
    state = db.get(ContentState, 1)
    if state is None:
        db.add(ContentState(id=1, version=2))
    else:
        state.version = state.version + 1


def current_content_version(db: Session) -> int:
    return db.scalar(select(ContentState.version).where(ContentState.id == 1)) or 0


def count(db: Session, stmt) -> int:
    return db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
