"""Loads and validates site content.

Sources
* JSON files in app/content/ — pages, services, products, tenders (edited in the repo);
* the database — News, Careers and Leadership (edited in the admin dashboard).

Design goals
* Invalid records never break the site: each item is validated on its own; a bad
  item is logged and skipped while the rest keep rendering.
* Cross references (related products/services, news links) are checked and dangling
  ones are dropped with a warning.
* Admin edits appear immediately in the process that made them and within ~1 s in
  every other worker (a cheap version check against the content_state row).
* If the database is unavailable the last good content keeps being served.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Generic, TypeVar

from pydantic import BaseModel, ValidationError

from app import db as database
from app.config import APP_DIR
from app.schemas.content import ContentItem, Job, LeaderProfile, NewsArticle, Pages, Product, Service, Tender

log = logging.getLogger("igo.content")

CONTENT_DIR = APP_DIR / "content"
DB_CHECK_INTERVAL = 1.0  # seconds between content-version checks per process
T = TypeVar("T", bound=ContentItem)


class ContentError(RuntimeError):
    """Raised when a content file cannot be used at all (e.g. invalid JSON)."""


@dataclass
class Collection(Generic[T]):
    items: list[T]
    by_slug: dict[str, T] = field(init=False)

    def __post_init__(self) -> None:
        self.items = sorted(self.items, key=lambda i: (i.order, i.slug))
        self.by_slug = {i.slug: i for i in self.items}

    def published(self) -> list[T]:
        return [i for i in self.items if i.published]

    def get(self, slug: str) -> T | None:
        item = self.by_slug.get(slug)
        return item if item and item.published else None


@dataclass
class LoadReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class ContentRepository:
    def __init__(self, content_dir: Path = CONTENT_DIR, auto_reload: bool = False,
                 use_database: bool = True) -> None:
        self.content_dir = content_dir
        self.auto_reload = auto_reload
        self.use_database = use_database
        self._lock = threading.RLock()
        self._mtimes: dict[str, float] = {}
        self._db_version: int | None = None
        self._next_db_check = 0.0
        self.report = LoadReport()
        self.version = 0
        self.news: Collection[NewsArticle] = Collection([])
        self.jobs: Collection[Job] = Collection([])
        self.leaders: Collection[LeaderProfile] = Collection([])
        self._load()

    # ------------------------------------------------------------------ loading
    def _read_json(self, name: str) -> object:
        path = self.content_dir / name
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise ContentError(f"missing content file {name}") from exc
        except json.JSONDecodeError as exc:
            raise ContentError(f"{name}: invalid JSON ({exc})") from exc

    def _load_collection(self, name: str, model: type[T], report: LoadReport) -> Collection[T]:
        raw = self._read_json(name)
        if not isinstance(raw, list):
            raise ContentError(f"{name}: expected a JSON array")
        items: list[T] = []
        seen: set[str] = set()
        for index, entry in enumerate(raw):
            try:
                item = model.model_validate(entry)
            except ValidationError as exc:
                label = entry.get("slug", f"#{index}") if isinstance(entry, dict) else f"#{index}"
                msg = f"{name}[{label}] skipped: {exc.error_count()} validation error(s): " + "; ".join(
                    f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()
                )
                report.errors.append(msg)
                log.error(msg)
                continue
            if item.slug in seen:
                msg = f"{name}: duplicate slug {item.slug!r} skipped"
                report.errors.append(msg)
                log.error(msg)
                continue
            seen.add(item.slug)
            items.append(item)
        return Collection(items)

    def _load_database(self, report: LoadReport) -> tuple[Collection, Collection, Collection, int | None] | None:
        """Published News, Careers and Leadership from the database, or None if it is unavailable."""
        if not self.use_database or database.SessionLocal is None:
            return Collection([]), Collection([]), Collection([]), None
        from app.models import current_content_version
        from app.services.db_content import load_published
        try:
            with database.SessionLocal() as session:
                version = current_content_version(session)
                published = load_published(session)
        except Exception as exc:  # noqa: BLE001 - never take the site down because of the DB
            msg = f"database content unavailable: {exc.__class__.__name__}"
            report.errors.append(msg)
            log.error(msg)
            return None
        report.errors.extend(published.errors)
        for e in published.errors:
            log.error(e)
        return Collection(published.news), Collection(published.jobs), Collection(published.leaders), version

    def _load(self) -> None:
        report = LoadReport()
        services = self._load_collection("services.json", Service, report)
        products = self._load_collection("products.json", Product, report)
        tenders = self._load_collection("tenders.json", Tender, report)
        try:
            pages = Pages.model_validate(self._read_json("pages.json"))
        except ValidationError as exc:
            # Page-level copy is required to render the site shell; fail loudly.
            raise ContentError(f"pages.json is invalid:\n{exc}") from exc

        loaded = self._load_database(report)
        news, jobs, leaders, db_version = loaded if loaded else (self.news, self.jobs, self.leaders,
                                                                 self._db_version)

        self._check_references(services, products, news, report)
        with self._lock:
            self.services, self.products, self.tenders, self.pages = services, products, tenders, pages
            self.news, self.jobs, self.leaders, self._db_version = news, jobs, leaders, db_version
            self.report = report
            self._mtimes = self._current_mtimes()
            self._next_db_check = time.monotonic() + DB_CHECK_INTERVAL
            self.version += 1
        for w in report.warnings:
            log.warning(w)

    def _reload_database_only(self) -> None:
        report = LoadReport(warnings=list(self.report.warnings))
        report.errors = [e for e in self.report.errors
                         if not e.startswith(("news[", "jobs[", "leaders[", "database"))]
        loaded = self._load_database(report)
        if loaded is None:
            with self._lock:
                self.report = report
                self._next_db_check = time.monotonic() + DB_CHECK_INTERVAL
            return
        news, jobs, leaders, db_version = loaded
        self._check_references(self.services, self.products, news, report)
        with self._lock:
            self.news, self.jobs, self.leaders, self._db_version = news, jobs, leaders, db_version
            self.report = report
            self._next_db_check = time.monotonic() + DB_CHECK_INTERVAL
            self.version += 1

    def _check_references(self, services, products, news, report: LoadReport) -> None:
        def prune(item: BaseModel, attr: str, valid: dict) -> BaseModel:
            refs = getattr(item, attr)
            good = [r for r in refs if r in valid]
            for r in set(refs) - set(good):
                report.warnings.append(f"{item.slug}.{attr}: unknown reference {r!r} removed")
            return item if good == refs else item.model_copy(update={attr: good})

        for coll, attrs in (
            (services, {"related_products": products.by_slug, "related_services": services.by_slug}),
            (products, {"related_products": products.by_slug, "related_services": services.by_slug}),
            (news, {"related": news.by_slug, "related_products": products.by_slug}),
        ):
            fixed = []
            for item in coll.items:
                for attr, valid in attrs.items():
                    item = prune(item, attr, valid)
                fixed.append(item)
            coll.items = fixed
            coll.by_slug = {i.slug: i for i in fixed}

    def _current_mtimes(self) -> dict[str, float]:
        return {p.name: p.stat().st_mtime for p in self.content_dir.glob("*.json")}

    # ------------------------------------------------------------------ freshness
    def refresh_if_changed(self) -> None:
        if self.auto_reload and self._current_mtimes() != self._mtimes:
            log.info("content files changed on disk, reloading")
            try:
                self._load()
            except ContentError as exc:  # keep serving the last good content
                log.error("content reload failed, keeping previous version: %s", exc)
                self._mtimes = self._current_mtimes()
            return
        if not self.use_database or database.SessionLocal is None or time.monotonic() < self._next_db_check:
            return
        from app.models import current_content_version
        try:
            with database.SessionLocal() as session:
                db_version = current_content_version(session)
        except Exception:  # noqa: BLE001
            self._next_db_check = time.monotonic() + DB_CHECK_INTERVAL
            return
        if db_version != self._db_version:
            self._reload_database_only()
        else:
            self._next_db_check = time.monotonic() + DB_CHECK_INTERVAL

    def invalidate(self) -> None:
        """Reload database content now (called after an admin change)."""
        self._reload_database_only()

    # ------------------------------------------------------------------ helpers
    def resolve(self, coll: Collection, slugs: list[str]) -> list:
        return [i for s in slugs if (i := coll.get(s))]

    def latest_news(self, limit: int = 3) -> list[NewsArticle]:
        items = self.news.published()
        dated = sorted(items, key=lambda a: (a.date is not None, a.date), reverse=True)
        return dated[:limit]


_repo: ContentRepository | None = None


def init_repository(auto_reload: bool) -> ContentRepository:
    global _repo
    _repo = ContentRepository(auto_reload=auto_reload)
    return _repo


def get_repository() -> ContentRepository:
    if _repo is None:
        raise RuntimeError("content repository not initialised")
    _repo.refresh_if_changed()
    return _repo
