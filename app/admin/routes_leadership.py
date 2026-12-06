"""Leadership profiles: list, create, edit, publish, preview (Admin and HR).

Trash, restore and permanent deletion use the shared /admin/{kind}/{id}/... routes in
routes_content.py. Every route checks the session and the "leadership" permission before
the request body is read; every POST also checks the CSRF token.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import ValidationError
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.admin.auth import AdminContext, admin_upload_form, check_csrf, require
from app.admin.common import admin_render, audit, content_changed, redirect
from app.admin.forms import LEADER_LISTS, FormResult, parse_leader, pending_to_text, sources_to_text
from app.admin.media import ImageUploadError, delete_if_unused, has_upload, save_image
from app.admin.routes_content import (
    TABS, _apply_action, _apply_common, _counts, _filtered, _form_values, _live_paths, _slug_taken, _snapshot,
    text_action,
)
from app.db import get_db
from app.dependencies import render
from app.models import LEADER_TEAMS, LeaderRecord, bump_content_version
from app.routers.leadership import profile_meta
from app.services.content_loader import get_repository
from app.services.db_content import leader_photo, leader_to_model

router = APIRouter(prefix="/admin")
LEADER_FIELDS = ("name", "slug", "status", "role", "team", "sort_order")
MAX_PROFILES = 100  # resource cap: the pages are designed for a leadership team, not a directory


def _render(request, ctx, rec, values, errors, status=200):
    title = f"Edit: {rec.name}" if rec else "New profile"
    return admin_render(request, "leadership_form.html", ctx, title=title, nav="leadership", rec=rec,
                        values=values, errors=errors, teams=LEADER_TEAMS, limits=LEADER_LISTS,
                        photo=leader_photo(rec) if rec else {}, status_code=status)


def _values(rec: LeaderRecord) -> dict:
    return {
        "name": rec.name, "role": rec.role, "team": rec.team, "summary": rec.summary, "bio": rec.bio,
        **{key: "\n".join(getattr(rec, key) or []) for key in LEADER_LISTS},
        "linkedin_url": rec.linkedin_url or "", "photo_alt": rec.photo_alt or "",
        "photo_x": str(rec.photo_x), "photo_y": str(rec.photo_y), "photo_zoom": str(rec.photo_zoom),
        "slug": rec.slug, "seo_title": rec.seo_title or "", "seo_description": rec.seo_description or "",
        "legacy_urls": "\n".join(rec.legacy_urls or []), "pending": pending_to_text(rec.pending),
        "sources": sources_to_text(rec.sources), "sort_order": str(rec.sort_order or 0),
    }


@router.get("/leadership", name="admin_leadership")
def leadership_list(request: Request, tab: str = "all", q: str = "",
                    ctx: AdminContext = Depends(require("leadership")), db: Session = Depends(get_db)):
    tab = tab if tab in dict(TABS) else "all"
    q = q.strip()[:100]
    founders_first = case((LeaderRecord.team == "founders", 0), else_=1)
    items = db.scalars(_filtered(LeaderRecord, tab, q)
                       .order_by(founders_first, LeaderRecord.sort_order, LeaderRecord.name)).all()
    return admin_render(request, "leadership_list.html", ctx, title="Leadership", nav="leadership", items=items,
                        tab=tab, q=q, tabs=TABS, counts=_counts(db, LeaderRecord),
                        photos={rec.id: leader_photo(rec) for rec in items})


@router.get("/leadership/new")
def leadership_new(request: Request, ctx: AdminContext = Depends(require("leadership"))):
    values = {"team": "leadership", "photo_x": "50", "photo_y": "30", "photo_zoom": "100", "sort_order": "100"}
    return _render(request, ctx, None, values, {})


@router.get("/leadership/{item_id}")
def leadership_edit(request: Request, item_id: int, ctx: AdminContext = Depends(require("leadership")),
                    db: Session = Depends(get_db)):
    rec = db.get(LeaderRecord, item_id)
    if rec is None:
        return redirect("/admin/leadership", "That profile no longer exists.", "error")
    return _render(request, ctx, rec, _values(rec), {})


def _save(request: Request, ctx: AdminContext, db: Session, rec: LeaderRecord | None, form):
    res: FormResult = parse_leader(form, _live_paths())
    is_new = rec is None
    if is_new and (db.scalar(select(func.count()).select_from(LeaderRecord)) or 0) >= MAX_PROFILES:
        res.errors["name"] = (f"The website can hold at most {MAX_PROFILES} profiles. Permanently delete "
                              "profiles you no longer need (Trash tab) first.")
    if res.ok and _slug_taken(db, LeaderRecord, res.data["slug"], rec.id if rec else None):
        res.errors["slug"] = "Another profile already uses this web address. Please change it."
    upload = form.get("photo")
    media = None
    if res.ok and has_upload(upload):
        try:
            media = save_image(db, upload, ctx.user.id)
        except ImageUploadError as exc:
            res.errors["photo"] = str(exc)
    if not res.ok:
        db.rollback()
        return _render(request, ctx, rec, _form_values(form), res.errors, status=422)

    before = None if is_new else _snapshot(rec, LEADER_FIELDS)
    if is_new:
        rec = LeaderRecord(created_by=ctx.user.id, legacy_urls=[], sources=[], pending=[])
        db.add(rec)
    d = res.data
    for key in ("name", "role", "team", "summary", "bio", *LEADER_LISTS, "linkedin_url", "photo_alt",
                "photo_x", "photo_y", "photo_zoom"):
        setattr(rec, key, d[key])
    _apply_common(rec, d, "/leadership", ctx)
    old_media = None
    if media is not None:
        old_media, rec.photo, rec.photo_static = rec.photo, media, None
    elif d["remove_photo"] and (rec.photo is not None or rec.photo_static):
        old_media, rec.photo, rec.photo_static = rec.photo, None, None
    outcome = _apply_action(rec, text_action(form))
    db.flush()
    bump_content_version(db)
    audit(db, request, ctx, "created" if is_new else outcome,
          f"Leadership: “{rec.name}” {'created' if is_new else outcome}", "leader", rec.id,
          {"before": before, "after": _snapshot(rec, LEADER_FIELDS)})
    db.commit()
    if old_media is not None:
        delete_if_unused(db, old_media)
        db.commit()
    content_changed()
    msg = {"published": "Profile published. It is now live on the Leadership and About pages.",
           "unpublished": "Profile unpublished. It is no longer visible on the website.",
           "saved": "Changes saved." + (" The live profile has been updated." if rec.is_published
                                         else " The profile is a draft.")}[outcome]
    return redirect(f"/admin/leadership/{rec.id}", msg)


@router.post("/leadership/new")
def leadership_create(request: Request, ctx: AdminContext = Depends(require("leadership")),
                      form=Depends(admin_upload_form), db: Session = Depends(get_db)):
    check_csrf(form, ctx)
    return _save(request, ctx, db, None, form)


@router.post("/leadership/{item_id}")
def leadership_update(request: Request, item_id: int, ctx: AdminContext = Depends(require("leadership")),
                      form=Depends(admin_upload_form), db: Session = Depends(get_db)):
    check_csrf(form, ctx)
    rec = db.get(LeaderRecord, item_id)
    if rec is None:
        return redirect("/admin/leadership", "That profile no longer exists.", "error")
    return _save(request, ctx, db, rec, form)


@router.get("/leadership/{item_id}/preview")
def leadership_preview(request: Request, item_id: int, ctx: AdminContext = Depends(require("leadership")),
                       db: Session = Depends(get_db)):
    rec = db.get(LeaderRecord, item_id)
    if rec is None:
        return redirect("/admin/leadership", "That profile no longer exists.", "error")
    try:
        leader = leader_to_model(rec)
    except ValidationError:
        return redirect(f"/admin/leadership/{rec.id}", "This profile can't be previewed until it is saved again.",
                        "error")
    meta = profile_meta(leader)
    meta.noindex = True
    others = [p for p in get_repository().leaders.published() if p.slug != leader.slug]
    resp = render(request, "leadership/detail.html", meta, leader=leader, others=others,
                  preview={"label": "profile", "state": rec.state_label, "edit": f"/admin/leadership/{rec.id}"})
    resp.headers["Cache-Control"] = "no-store"
    return resp
