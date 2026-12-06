"""Bridge between the database (admin-managed News, Careers and Leadership) and the site's content models.

Rows are converted into the same Pydantic models the templates already use, so pages,
sitemap, redirects and structured data work unchanged whether content comes from JSON
or from the database.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from PIL import Image
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import APP_DIR
from app.db import utcnow
from app.models import LEADER_TEAMS, AuditLog, JobRecord, LeaderRecord, NewsRecord, bump_content_version
from app.schemas.content import Job, LeaderProfile, NewsArticle
from app.templating import STATIC_DIR, static_url
from app.validation import linkedin_profile_url

log = logging.getLogger("igo.content.db")
SEED_DIR = APP_DIR / "content" / "seed"

NEWS_SEO_SUFFIX = "News from IGO Solutions, technology for ports, shipping and logistics."
JOB_SEO_SUFFIX = "Careers at IGO Solutions. Apply by email to the HR team."
LEADER_SEO_SUFFIX = "Leadership team of IGO Solutions, technology for ports, shipping and logistics."
# Portraits bundled with the site: app/static/images/leadership/<name>.webp and <name>-480.webp
STATIC_PHOTO_RE = re.compile(r"^images/leadership/[a-z0-9]+(?:-[a-z0-9]+)*$")


def describe(text: str, suffix: str, limit: int = 160) -> str:
    """Meta description from free text: 50–160 characters, cut on a word boundary."""
    text = " ".join((text or "").split())
    if len(text) < 50:
        text = f"{text} {suffix}".strip()
    if len(text) > limit:
        cut = text[: limit - 1].rsplit(" ", 1)[0].rstrip(",;:.")
        text = cut + "…"
    return text


def paragraphs(body: str) -> list[str]:
    parts = re.split(r"\n\s*\n", (body or "").replace("\r\n", "\n"))
    return [" ".join(p.split()) for p in parts if p.strip()]


def published_filter(model):
    return (model.status == "published") & (model.deleted_at.is_(None))


# ---------------------------------------------------------------------------- to models
def news_to_model(rec: NewsRecord) -> NewsArticle:
    cover = rec.cover_image
    return NewsArticle.model_validate({
        "slug": rec.slug,
        "order": rec.sort_order,
        "published": rec.is_published,
        "legacy_urls": rec.legacy_urls or [],
        "sources": rec.sources or [],
        "pending": rec.pending or [],
        "seo": {"title": rec.seo_title or None,
                "description": rec.seo_description or describe(rec.summary, NEWS_SEO_SUFFIX)},
        "title": rec.title,
        "category": rec.category,
        "date": rec.article_date,
        "date_precision": rec.date_precision if rec.article_date else "unknown",
        "summary": rec.summary,
        "body": paragraphs(rec.body) or [rec.summary],
        "topics": rec.topics or [],
        "modules": rec.modules or [],
        "rights_note": rec.rights_note or None,
        "related": rec.related_news or [],
        "related_products": rec.related_products or [],
        "cover_image": cover.public_url if cover else None,
        "cover_image_small": cover.public_small_url if cover else None,
        "cover_width": cover.width if cover else None,
        "cover_height": cover.height if cover else None,
        "cover_alt": rec.cover_alt if cover else None,
    })


def job_to_model(rec: JobRecord) -> Job:
    return Job.model_validate({
        "slug": rec.slug,
        "order": rec.sort_order,
        "published": rec.is_published,
        "legacy_urls": rec.legacy_urls or [],
        "sources": rec.sources or [],
        "pending": rec.pending or [],
        "seo": {"title": rec.seo_title or None,
                "description": rec.seo_description or describe(
                    f"{rec.title}{' role in ' + rec.location if rec.location else ''}. {rec.summary}",
                    JOB_SEO_SUFFIX)},
        "title": rec.title,
        "summary": rec.summary,
        "location": rec.location or None,
        "employment_type": rec.employment_type or None,
        "experience": rec.experience or None,
        "skills": rec.skills or [],
        "skills_note": rec.skills_note or None,
        "responsibilities": rec.responsibilities or [],
        "status": rec.vacancy_status,
        "closing_date": rec.closing_date,
        "date_posted": rec.published_at.date() if rec.published_at else None,
    })


def static_photo(path: str | None) -> tuple[str, str] | None:
    """(large, small) URLs of a bundled portrait, or None if the path isn't a bundled portrait."""
    if not path or not STATIC_PHOTO_RE.match(path):
        return None
    if not (STATIC_DIR / f"{path}.webp").is_file() or not (STATIC_DIR / f"{path}-480.webp").is_file():
        return None
    return static_url(f"{path}.webp"), static_url(f"{path}-480.webp")


@lru_cache(maxsize=64)
def _image_size(path: str, mtime: float) -> tuple[int, int]:
    with Image.open(STATIC_DIR / path) as im:
        return im.size


def leader_photo(rec: LeaderRecord) -> dict:
    media = rec.photo
    if media is not None:
        small_w = min(800, media.width)
        return {"photo": media.public_url, "photo_small": media.public_small_url,
                "photo_srcset": f"{media.public_small_url} {small_w}w, {media.public_url} {media.width}w",
                "photo_width": media.width, "photo_height": media.height}
    bundled = static_photo(rec.photo_static)
    if bundled:
        rel = f"{rec.photo_static}.webp"
        width, height = _image_size(rel, (STATIC_DIR / rel).stat().st_mtime)
        return {"photo": bundled[0], "photo_small": bundled[1],
                "photo_srcset": f"{bundled[1]} 480w, {bundled[0]} {width}w",
                "photo_width": width, "photo_height": height}
    return {}


def leader_to_model(rec: LeaderRecord) -> LeaderProfile:
    return LeaderProfile.model_validate({
        "slug": rec.slug,
        "order": rec.sort_order,
        "published": rec.is_published,
        "legacy_urls": rec.legacy_urls or [],
        "sources": rec.sources or [],
        "pending": rec.pending or [],
        "seo": {"title": rec.seo_title or None,
                "description": rec.seo_description or describe(f"{rec.name}, {rec.role}. {rec.summary}",
                                                               LEADER_SEO_SUFFIX)},
        "name": rec.name,
        "role": rec.role,
        "team": rec.team,
        "team_label": LEADER_TEAMS.get(rec.team, rec.team),
        "summary": rec.summary,
        "bio": paragraphs(rec.bio) or [rec.summary],
        "focus_areas": rec.focus_areas or [],
        "projects": rec.projects or [],
        "previous_roles": rec.previous_roles or [],
        "education": rec.education or [],
        "recognition": rec.recognition or [],
        # Defence in depth: only a well-formed LinkedIn profile link is ever rendered.
        "linkedin_url": linkedin_profile_url(rec.linkedin_url or ""),
        "photo_alt": rec.photo_alt or f"Portrait of {rec.name}",
        "photo_x": min(100, max(0, rec.photo_x if rec.photo_x is not None else 50)),
        "photo_y": min(100, max(0, rec.photo_y if rec.photo_y is not None else 30)),
        "photo_zoom": min(250, max(100, rec.photo_zoom or 100)),
        **leader_photo(rec),
    })


@dataclass
class PublishedContent:
    news: list[NewsArticle] = field(default_factory=list)
    jobs: list[Job] = field(default_factory=list)
    leaders: list[LeaderProfile] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def load_published(db: Session) -> PublishedContent:
    out = PublishedContent()
    for label, model, convert, target in (("news", NewsRecord, news_to_model, out.news),
                                          ("jobs", JobRecord, job_to_model, out.jobs),
                                          ("leaders", LeaderRecord, leader_to_model, out.leaders)):
        for rec in db.scalars(select(model).where(published_filter(model))):
            try:
                target.append(convert(rec))
            except ValidationError as exc:
                out.errors.append(f"{label}[{rec.slug}] skipped: {exc.error_count()} validation error(s)")
    return out


# ---------------------------------------------------------------------------- seeding
def _news_from_json(d: dict) -> NewsRecord:
    from datetime import date
    return NewsRecord(
        slug=d["slug"], title=d["title"], category=d["category"],
        article_date=date.fromisoformat(d["date"]) if d.get("date") else None,
        date_precision=d.get("date_precision", "day"), summary=d["summary"],
        body="\n\n".join(d["body"]), topics=d.get("topics", []), modules=d.get("modules", []),
        related_products=d.get("related_products", []), related_news=d.get("related", []),
        rights_note=d.get("rights_note"), sort_order=d.get("order", 0),
        seo_title=d["seo"].get("title"), seo_description=d["seo"]["description"],
        legacy_urls=d.get("legacy_urls", []), sources=d.get("sources", []), pending=d.get("pending", []),
        status="published" if d.get("published", True) else "draft", published_at=utcnow(),
    )


def _job_from_json(d: dict) -> JobRecord:
    return JobRecord(
        slug=d["slug"], title=d["title"], summary=d["summary"], location=d.get("location"),
        employment_type=d.get("employment_type"), experience=d.get("experience"),
        skills=d.get("skills", []), skills_note=d.get("skills_note"),
        responsibilities=d.get("responsibilities", []), vacancy_status=d.get("status", "unverified"),
        sort_order=d.get("order", 0), seo_title=d["seo"].get("title"), seo_description=d["seo"]["description"],
        legacy_urls=d.get("legacy_urls", []), sources=d.get("sources", []), pending=d.get("pending", []),
        status="published" if d.get("published", True) else "draft", published_at=utcnow(),
    )


def _leader_from_json(d: dict) -> LeaderRecord:
    return LeaderRecord(
        slug=d["slug"], name=d["name"], role=d["role"], team=d["team"], summary=d["summary"],
        bio="\n\n".join(d["bio"]), focus_areas=d.get("focus_areas", []), projects=d.get("projects", []),
        previous_roles=d.get("previous_roles", []), education=d.get("education", []),
        recognition=d.get("recognition", []), linkedin_url=d.get("linkedin_url"),
        photo_static=d.get("photo"), photo_alt=d.get("photo_alt"), photo_x=d.get("photo_x", 50),
        photo_y=d.get("photo_y", 30), photo_zoom=d.get("photo_zoom", 100), sort_order=d.get("order", 0),
        seo_title=d.get("seo_title"), seo_description=d.get("seo_description"),
        legacy_urls=d.get("legacy_urls", []), sources=d.get("sources", []), pending=d.get("pending", []),
        status="published" if d.get("published", True) else "draft", published_at=utcnow(),
    )


def seed_if_empty(db: Session, seed_dir: Path = SEED_DIR) -> dict[str, int]:
    """Import the original News, Careers and Leadership JSON once, when each table is empty.

    A table that staff emptied on purpose (the activity log shows permanent deletions) is
    left empty, so deleted content never reappears after a restart or deploy."""
    added = {"news": 0, "jobs": 0, "leaders": 0}
    for key, model, entity, file_name, build in (
            ("news", NewsRecord, "news", "news.json", _news_from_json),
            ("jobs", JobRecord, "job", "careers.json", _job_from_json),
            ("leaders", LeaderRecord, "leader", "leadership.json", _leader_from_json)):
        if db.scalar(select(func.count()).select_from(model)):
            continue
        if db.scalar(select(AuditLog.id).where(AuditLog.entity_type == entity, AuditLog.action == "deleted")
                     .limit(1)) is not None:
            continue
        for d in json.loads((seed_dir / file_name).read_text(encoding="utf-8")):
            db.add(build(d))
            added[key] += 1
    if any(added.values()):
        bump_content_version(db)
    return added
