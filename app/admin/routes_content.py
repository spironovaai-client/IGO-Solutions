"""Dashboard plus News and Careers management (list, create, edit, publish, preview, trash).

The trash / restore / delete routes at the end also serve Leadership (routes_leadership.py)."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.admin.auth import AdminContext, AdminForbidden, admin_form, admin_upload_form, check_csrf, require
from app.admin.common import admin_render, audit, content_changed, redirect
from app.admin.forms import (
    DATE_PRECISIONS, EMPLOYMENT_TYPES, NEWS_CATEGORIES, VACANCY_STATUSES, FormResult, parse_job, parse_news,
    pending_to_text, sources_to_text,
)
from app.admin.media import ImageUploadError, delete_if_unused, has_upload, save_image
from app.db import get_db, utcnow
from app.dependencies import render
from app.models import AuditLog, JobRecord, LeaderRecord, NewsRecord, bump_content_version
from app.seo import PageMeta, crumbs
from app.services.content_loader import get_repository
from app.services.db_content import job_to_model, news_to_model

router = APIRouter(prefix="/admin")
TABS = [("all", "All"), ("published", "Published"), ("draft", "Drafts"), ("trash", "Trash")]


# --------------------------------------------------------------------------- shared helpers
def _filtered(model, tab: str, q: str):
    stmt = select(model)
    if tab == "trash":
        stmt = stmt.where(model.deleted_at.is_not(None))
    else:
        stmt = stmt.where(model.deleted_at.is_(None))
        if tab in ("published", "draft"):
            stmt = stmt.where(model.status == tab)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(func.lower(model.title).like(like), func.lower(model.slug).like(like)))
    return stmt


def _counts(db: Session, model) -> dict[str, int]:
    def n(stmt) -> int:
        return db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    return {tab: n(_filtered(model, tab, "")) for tab, _ in TABS}


def _form_values(form) -> dict:
    values = {k: v for k, v in form.multi_items() if isinstance(v, str)}
    values["related_products"] = form.getlist("related_products")
    values["related_news"] = form.getlist("related_news")
    return values


def _live_paths() -> set[str]:
    repo = get_repository()
    return {f"{prefix}/{i.slug}" for prefix, coll in (("/services", repo.services), ("/products", repo.products),
                                                       ("/careers", repo.jobs), ("/news", repo.news),
                                                       ("/leadership", repo.leaders))
            for i in coll.published()}


def _apply_common(rec, data: dict, prefix: str, ctx: AdminContext) -> None:
    old_slug = rec.slug
    rec.slug = data["slug"]
    legacy = list(data["legacy_urls"])
    if old_slug and old_slug != rec.slug and rec.published_at is not None:
        old_path = f"{prefix}/{old_slug}"
        if old_path not in legacy:
            legacy.append(old_path)  # keep the old address working (301)
    rec.legacy_urls = legacy
    for key in ("seo_title", "seo_description", "pending", "sources", "sort_order"):
        setattr(rec, key, data[key])
    rec.updated_by = ctx.user.id


def _apply_action(rec, action: str) -> str:
    if action == "publish":
        rec.status = "published"
        rec.published_at = rec.published_at or utcnow()
        return "published"
    if action == "unpublish":
        rec.status = "draft"
        return "unpublished"
    return "saved"


def _slug_taken(db: Session, model, slug: str, own_id: int | None) -> bool:
    return db.scalar(select(model.id).where(model.slug == slug, model.id != (own_id or 0))) is not None


def _snapshot(rec, fields: tuple[str, ...]) -> dict:
    out = {}
    for f in fields:
        v = getattr(rec, f)
        out[f] = v.isoformat() if isinstance(v, date) else v
    return out


NEWS_FIELDS = ("title", "slug", "status", "category", "article_date", "summary")
JOB_FIELDS = ("title", "slug", "status", "vacancy_status", "location", "closing_date")
LEADER_FIELDS = ("name", "slug", "status", "role", "team", "sort_order")
SNAPSHOT_FIELDS = {"news": NEWS_FIELDS, "job": JOB_FIELDS, "leader": LEADER_FIELDS}


# --------------------------------------------------------------------------- dashboard
@router.get("", name="admin_dashboard")
def dashboard(request: Request, ctx: AdminContext = Depends(require("dashboard")), db: Session = Depends(get_db)):
    live = JobRecord.deleted_at.is_(None)
    jobs_by_status = dict(db.execute(select(JobRecord.vacancy_status, func.count()).where(
        live, JobRecord.status == "published").group_by(JobRecord.vacancy_status)).all())
    job_counts = _counts(db, JobRecord)
    today = date.today()
    overdue = db.scalars(select(JobRecord).where(live, JobRecord.vacancy_status == "open",
                                                 JobRecord.closing_date < today)).all()
    alerts = []
    for job in overdue:
        alerts.append({"kind": "warning", "text": f"“{job.title}” is still marked open but its closing date has passed.",
                       "href": f"/admin/careers/{job.id}"})
    unverified = jobs_by_status.get("unverified", 0)
    if unverified:
        alerts.append({"kind": "info", "text": f"{unverified} published vacanc{'y has' if unverified == 1 else 'ies have'} "
                       "the status “To be confirmed”. Mark each one open or closed.", "href": "/admin/careers"})
    news_counts = latest_news = None
    if ctx.can("news"):
        news_counts = _counts(db, NewsRecord)
        latest_news = db.scalars(select(NewsRecord).where(NewsRecord.deleted_at.is_(None))
                                 .order_by(NewsRecord.updated_at.desc()).limit(5)).all()
        newest = db.scalar(select(func.max(NewsRecord.article_date)).where(
            NewsRecord.deleted_at.is_(None), NewsRecord.status == "published"))
        if newest is None or (today - newest).days > 180:
            alerts.append({"kind": "info", "text": "No news has been published in the last six months. Recent "
                           "announcements help visitors and search engines.", "href": "/admin/news/new",
                           "link": "Write an article"})
        cert = get_repository().pages.resources.certificate
        days = (cert.valid_until - today).days
        if days <= 120:
            alerts.append({"kind": "warning", "text": f"The ISO/IEC 27001 certificate shown on the website expires in "
                           f"{days} days ({cert.valid_until:%d %B %Y}). Update it once renewed.", "href": None})
    latest_jobs = db.scalars(select(JobRecord).where(live).order_by(JobRecord.updated_at.desc()).limit(5)).all()
    leader_counts = _counts(db, LeaderRecord) if ctx.can("leadership") else None
    activity_stmt = select(AuditLog).order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(8)
    if not ctx.can("activity"):
        visible = [e for e, perm in (("job", "careers"), ("leader", "leadership")) if ctx.can(perm)]
        activity_stmt = activity_stmt.where(AuditLog.entity_type.in_(visible))
    return admin_render(request, "dashboard.html", ctx, title="Dashboard", nav="dashboard",
                        jobs_by_status=jobs_by_status, job_counts=job_counts, news_counts=news_counts,
                        latest_news=latest_news, latest_jobs=latest_jobs, alerts=alerts, leader_counts=leader_counts,
                        activity=db.scalars(activity_stmt).all())


# --------------------------------------------------------------------------- news
def _news_render(request, ctx, db, rec, values, errors, status=200):
    repo = get_repository()
    others = db.scalars(select(NewsRecord).where(NewsRecord.deleted_at.is_(None), NewsRecord.id != (rec.id if rec else 0))
                        .order_by(NewsRecord.title)).all()
    title = f"Edit: {rec.title}" if rec else "New article"
    return admin_render(request, "news_form.html", ctx, title=title, nav="news", rec=rec, values=values,
                        errors=errors, categories=NEWS_CATEGORIES, precisions=DATE_PRECISIONS,
                        products=repo.products.published(), other_news=others, status_code=status)


def _news_values(rec: NewsRecord) -> dict:
    return {
        "title": rec.title, "slug": rec.slug, "category": rec.category,
        "article_date": rec.article_date.isoformat() if rec.article_date else "",
        "date_precision": rec.date_precision, "summary": rec.summary, "body": rec.body,
        "topics": "\n".join(rec.topics or []), "modules": "\n".join(rec.modules or []),
        "rights_note": rec.rights_note or "", "cover_alt": rec.cover_alt or "",
        "related_products": rec.related_products or [], "related_news": rec.related_news or [],
        "seo_title": rec.seo_title or "", "seo_description": rec.seo_description or "",
        "legacy_urls": "\n".join(rec.legacy_urls or []), "pending": pending_to_text(rec.pending),
        "sources": sources_to_text(rec.sources), "sort_order": str(rec.sort_order or 0),
    }


@router.get("/news", name="admin_news")
def news_list(request: Request, tab: str = "all", q: str = "", ctx: AdminContext = Depends(require("news")),
              db: Session = Depends(get_db)):
    tab = tab if tab in dict(TABS) else "all"
    q = q.strip()[:100]
    items = db.scalars(_filtered(NewsRecord, tab, q).order_by(NewsRecord.updated_at.desc())).all()
    return admin_render(request, "news_list.html", ctx, title="News", nav="news", items=items, tab=tab, q=q,
                        tabs=TABS, counts=_counts(db, NewsRecord))


@router.get("/news/new")
def news_new(request: Request, ctx: AdminContext = Depends(require("news")), db: Session = Depends(get_db)):
    values = {"category": "Company news", "article_date": date.today().isoformat(), "date_precision": "day"}
    return _news_render(request, ctx, db, None, values, {})


@router.get("/news/{item_id}")
def news_edit(request: Request, item_id: int, ctx: AdminContext = Depends(require("news")),
              db: Session = Depends(get_db)):
    rec = db.get(NewsRecord, item_id)
    if rec is None:
        return redirect("/admin/news", "That article no longer exists.", "error")
    return _news_render(request, ctx, db, rec, _news_values(rec), {})


def _save_news(request, ctx, db, rec: NewsRecord | None, form):
    repo = get_repository()
    news_slugs = set(db.scalars(select(NewsRecord.slug)).all())
    res: FormResult = parse_news(form, set(repo.products.by_slug), news_slugs, _live_paths())
    is_new = rec is None
    if res.ok and _slug_taken(db, NewsRecord, res.data["slug"], rec.id if rec else None):
        res.errors["slug"] = "Another article already uses this web address. Please change it."
    upload = form.get("cover_image")
    keeps_cover = bool(rec and rec.cover_image_id and not res.data.get("remove_cover"))
    if (has_upload(upload) or keeps_cover) and not res.data.get("cover_alt"):
        res.errors["cover_alt"] = "Please describe the image for people who use screen readers."
    media = None
    if res.ok and has_upload(upload):
        try:
            media = save_image(db, upload, ctx.user.id)
        except ImageUploadError as exc:
            res.errors["cover_image"] = str(exc)
    if not res.ok:
        db.rollback()
        return _news_render(request, ctx, db, rec, _form_values(form), res.errors, status=422)

    before = None if is_new else _snapshot(rec, NEWS_FIELDS)
    if is_new:
        rec = NewsRecord(created_by=ctx.user.id, legacy_urls=[], sources=[], pending=[])
        db.add(rec)
    d = res.data
    for key in ("title", "category", "article_date", "date_precision", "summary", "body", "topics", "modules",
                "rights_note", "related_products", "related_news", "cover_alt"):
        setattr(rec, key, d[key])
    _apply_common(rec, d, "/news", ctx)
    old_media = None
    if media is not None:
        old_media, rec.cover_image = rec.cover_image, media
    elif d["remove_cover"] and rec.cover_image is not None:
        old_media, rec.cover_image, rec.cover_alt = rec.cover_image, None, None
    outcome = _apply_action(rec, text_action(form))
    db.flush()
    bump_content_version(db)
    audit(db, request, ctx, "created" if is_new else outcome, f"News: “{rec.title}” {'created' if is_new else outcome}",
          "news", rec.id, {"before": before, "after": _snapshot(rec, NEWS_FIELDS)})
    db.commit()
    if old_media is not None:
        delete_if_unused(db, old_media)
        db.commit()
    content_changed()
    live = rec.is_published
    msg = {"published": "Article published. It is now live on the website.",
           "unpublished": "Article unpublished. It is no longer visible on the website.",
           "saved": "Changes saved." + (" The live page has been updated." if live else " The article is a draft.")}[outcome]
    return redirect(f"/admin/news/{rec.id}", msg)


def text_action(form) -> str:
    action = form.get("action")
    return action if action in ("save", "publish", "unpublish") else "save"


@router.post("/news/new")
def news_create(request: Request, ctx: AdminContext = Depends(require("news")), form=Depends(admin_upload_form),
                db: Session = Depends(get_db)):
    check_csrf(form, ctx)
    return _save_news(request, ctx, db, None, form)


@router.post("/news/{item_id}")
def news_update(request: Request, item_id: int, ctx: AdminContext = Depends(require("news")),
                form=Depends(admin_upload_form), db: Session = Depends(get_db)):
    check_csrf(form, ctx)
    rec = db.get(NewsRecord, item_id)
    if rec is None:
        return redirect("/admin/news", "That article no longer exists.", "error")
    return _save_news(request, ctx, db, rec, form)


@router.get("/news/{item_id}/preview")
def news_preview(request: Request, item_id: int, ctx: AdminContext = Depends(require("news")),
                 db: Session = Depends(get_db)):
    rec = db.get(NewsRecord, item_id)
    if rec is None:
        return redirect("/admin/news", "That article no longer exists.", "error")
    repo = get_repository()
    article = news_to_model(rec)
    meta = PageMeta(title=article.seo.title or article.title, description=article.seo.description,
                    path=f"/news/{article.slug}", og_type="article", noindex=True, nav_key="news",
                    breadcrumbs=crumbs(("News", "/news"), (article.title, f"/news/{article.slug}")))
    resp = render(request, "news/detail.html", meta, article=article,
                  related=repo.resolve(repo.news, article.related),
                  related_products=repo.resolve(repo.products, article.related_products),
                  preview={"label": "article", "state": rec.state_label, "edit": f"/admin/news/{rec.id}"})
    resp.headers["Cache-Control"] = "no-store"
    return resp


# --------------------------------------------------------------------------- careers
def _job_render(request, ctx, rec, values, errors, status=200):
    title = f"Edit: {rec.title}" if rec else "New vacancy"
    return admin_render(request, "careers_form.html", ctx, title=title, nav="careers", rec=rec, values=values,
                        errors=errors, employment_types=EMPLOYMENT_TYPES, vacancy_statuses=VACANCY_STATUSES,
                        status_code=status)


def _job_values(rec: JobRecord) -> dict:
    return {
        "title": rec.title, "slug": rec.slug, "summary": rec.summary, "location": rec.location or "",
        "employment_type": rec.employment_type or "", "experience": rec.experience or "",
        "vacancy_status": rec.vacancy_status, "closing_date": rec.closing_date.isoformat() if rec.closing_date else "",
        "skills": "\n".join(rec.skills or []), "skills_note": rec.skills_note or "",
        "responsibilities": "\n".join(rec.responsibilities or []),
        "seo_title": rec.seo_title or "", "seo_description": rec.seo_description or "",
        "legacy_urls": "\n".join(rec.legacy_urls or []), "pending": pending_to_text(rec.pending),
        "sources": sources_to_text(rec.sources), "sort_order": str(rec.sort_order or 0),
    }


@router.get("/careers", name="admin_careers")
def careers_list(request: Request, tab: str = "all", q: str = "", ctx: AdminContext = Depends(require("careers")),
                 db: Session = Depends(get_db)):
    tab = tab if tab in dict(TABS) else "all"
    q = q.strip()[:100]
    items = db.scalars(_filtered(JobRecord, tab, q).order_by(JobRecord.sort_order, JobRecord.title)).all()
    return admin_render(request, "careers_list.html", ctx, title="Careers", nav="careers", items=items, tab=tab,
                        q=q, tabs=TABS, counts=_counts(db, JobRecord), today=date.today())


@router.get("/careers/new")
def careers_new(request: Request, ctx: AdminContext = Depends(require("careers"))):
    values = {"location": "Chennai, India", "employment_type": "Full-time", "vacancy_status": "open"}
    return _job_render(request, ctx, None, values, {})


@router.get("/careers/{item_id}")
def careers_edit(request: Request, item_id: int, ctx: AdminContext = Depends(require("careers")),
                 db: Session = Depends(get_db)):
    rec = db.get(JobRecord, item_id)
    if rec is None:
        return redirect("/admin/careers", "That vacancy no longer exists.", "error")
    return _job_render(request, ctx, rec, _job_values(rec), {})


def _save_job(request, ctx, db, rec: JobRecord | None, form):
    res = parse_job(form, _live_paths())
    is_new = rec is None
    if res.ok and _slug_taken(db, JobRecord, res.data["slug"], rec.id if rec else None):
        res.errors["slug"] = "Another vacancy already uses this web address. Please change it."
    if not res.ok:
        return _job_render(request, ctx, rec, _form_values(form), res.errors, status=422)
    before = None if is_new else _snapshot(rec, JOB_FIELDS)
    if is_new:
        rec = JobRecord(created_by=ctx.user.id, legacy_urls=[], sources=[], pending=[])
        db.add(rec)
    d = res.data
    for key in ("title", "summary", "location", "employment_type", "experience", "vacancy_status",
                "closing_date", "skills", "skills_note", "responsibilities"):
        setattr(rec, key, d[key])
    _apply_common(rec, d, "/careers", ctx)
    outcome = _apply_action(rec, text_action(form))
    db.flush()
    bump_content_version(db)
    audit(db, request, ctx, "created" if is_new else outcome, f"Vacancy: “{rec.title}” {'created' if is_new else outcome}",
          "job", rec.id, {"before": before, "after": _snapshot(rec, JOB_FIELDS)})
    db.commit()
    content_changed()
    msg = {"published": "Vacancy published. It is now live on the Careers page.",
           "unpublished": "Vacancy unpublished. It is no longer visible on the website.",
           "saved": "Changes saved." + (" The live page has been updated." if rec.is_published
                                         else " The vacancy is a draft.")}[outcome]
    return redirect(f"/admin/careers/{rec.id}", msg)


@router.post("/careers/new")
def careers_create(request: Request, ctx: AdminContext = Depends(require("careers")), form=Depends(admin_form),
                   db: Session = Depends(get_db)):
    check_csrf(form, ctx)
    return _save_job(request, ctx, db, None, form)


@router.post("/careers/{item_id}")
def careers_update(request: Request, item_id: int, ctx: AdminContext = Depends(require("careers")),
                   form=Depends(admin_form), db: Session = Depends(get_db)):
    check_csrf(form, ctx)
    rec = db.get(JobRecord, item_id)
    if rec is None:
        return redirect("/admin/careers", "That vacancy no longer exists.", "error")
    return _save_job(request, ctx, db, rec, form)


@router.get("/careers/{item_id}/preview")
def careers_preview(request: Request, item_id: int, ctx: AdminContext = Depends(require("careers")),
                    db: Session = Depends(get_db)):
    rec = db.get(JobRecord, item_id)
    if rec is None:
        return redirect("/admin/careers", "That vacancy no longer exists.", "error")
    repo = get_repository()
    job = job_to_model(rec)
    meta = PageMeta(title=job.seo.title or job.title, description=job.seo.description,
                    path=f"/careers/{job.slug}", noindex=True, nav_key="careers",
                    breadcrumbs=crumbs(("Careers", "/careers"), (job.title, f"/careers/{job.slug}")))
    resp = render(request, "careers/detail.html", meta, job=job, page=repo.pages.careers,
                  other_jobs=[j for j in repo.jobs.published() if j.slug != job.slug],
                  preview={"label": "vacancy", "state": rec.state_label, "edit": f"/admin/careers/{rec.id}"})
    resp.headers["Cache-Control"] = "no-store"
    return resp


# --------------------------------------------------------------------------- trash / restore / delete
KINDS = {"news": (NewsRecord, "news", "article", "news"), "careers": (JobRecord, "job", "vacancy", "careers"),
         "leadership": (LeaderRecord, "leader", "profile", "leadership")}


def _kind(kind: str):
    if kind not in KINDS:
        raise HTTPException(status_code=404)
    return KINDS[kind]


@router.post("/{kind}/{item_id}/trash")
def move_to_trash(request: Request, kind: str, item_id: int, ctx: AdminContext = Depends(require("dashboard")),
                  form=Depends(admin_form), db: Session = Depends(get_db)):
    model, entity, noun, perm = _kind(kind)
    if not ctx.can(perm):
        raise AdminForbidden()
    check_csrf(form, ctx)
    rec = db.get(model, item_id)
    if rec is None or rec.deleted_at:
        return redirect(f"/admin/{kind}", f"That {noun} is already in the trash.", "error")
    rec.deleted_at = utcnow()
    rec.updated_by = ctx.user.id
    bump_content_version(db)
    audit(db, request, ctx, "trashed", f"{noun.title()}: “{rec.title}” moved to trash", entity, rec.id)
    db.commit()
    content_changed()
    return redirect(f"/admin/{kind}", f"“{rec.title}” was moved to the trash and removed from the website. "
                                      "You can restore it from the Trash tab.")


@router.post("/{kind}/{item_id}/restore")
def restore(request: Request, kind: str, item_id: int, ctx: AdminContext = Depends(require("dashboard")),
            form=Depends(admin_form), db: Session = Depends(get_db)):
    model, entity, noun, perm = _kind(kind)
    if not ctx.can(perm):
        raise AdminForbidden()
    check_csrf(form, ctx)
    rec = db.get(model, item_id)
    if rec is None or not rec.deleted_at:
        return redirect(f"/admin/{kind}", f"That {noun} isn't in the trash.", "error")
    rec.deleted_at = None
    rec.updated_by = ctx.user.id
    bump_content_version(db)
    audit(db, request, ctx, "restored", f"{noun.title()}: “{rec.title}” restored", entity, rec.id)
    db.commit()
    content_changed()
    where = "It is live on the website again." if rec.status == "published" else "It is saved as a draft."
    return redirect(f"/admin/{kind}/{rec.id}", f"“{rec.title}” was restored. {where}")


@router.post("/{kind}/{item_id}/delete")
def delete_forever(request: Request, kind: str, item_id: int, ctx: AdminContext = Depends(require("dashboard")),
                   form=Depends(admin_form), db: Session = Depends(get_db)):
    model, entity, noun, perm = _kind(kind)
    if not ctx.can(perm):
        raise AdminForbidden()
    check_csrf(form, ctx)
    rec = db.get(model, item_id)
    if rec is None:
        return redirect(f"/admin/{kind}?tab=trash", f"That {noun} no longer exists.", "error")
    if not rec.deleted_at:
        return redirect(f"/admin/{kind}/{rec.id}", f"Move the {noun} to the trash before deleting it permanently.",
                        "error")
    title = rec.title
    media = getattr(rec, "cover_image", None) or getattr(rec, "photo", None)
    audit(db, request, ctx, "deleted", f"{noun.title()}: “{title}” permanently deleted", entity, rec.id,
          {"before": _snapshot(rec, SNAPSHOT_FIELDS[entity])})
    db.delete(rec)
    bump_content_version(db)
    db.commit()
    if media is not None:
        delete_if_unused(db, media)
        db.commit()
    content_changed()
    return redirect(f"/admin/{kind}?tab=trash", f"“{title}” was permanently deleted.")
