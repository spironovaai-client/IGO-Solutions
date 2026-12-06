"""Leadership: public pages, Admin/HR management, and input validation / abuse cases."""

from __future__ import annotations

import html
import io
import json
import re

import pytest
from PIL import Image
from sqlalchemy import func, select

from app.admin import routes_leadership
from app.config import get_settings
from app.db import session_scope
from app.models import AuditLog, LeaderRecord, MediaFile, bump_content_version
from app.services.content_loader import get_repository
from app.services.db_content import seed_if_empty
from app.validation import clean_text, is_job_title, is_person_name, linkedin_profile_url
from tests.helpers import admin_csrf

SEEDED = ["rajan-rengarajan", "jay-pandya", "suresh-kumar", "venkadesh-subbiah", "sugith",
          "viswanathan-gopalan", "vinitha-mohanakrishnan"]

PROFILE = {
    "name": "Priya Raman", "role": "Head of Delivery", "team": "leadership",
    "summary": "Priya leads delivery for terminal automation programmes across IGO's offshore teams.",
    "bio": "Priya joined IGO to lead delivery for terminal automation programmes.\n\n"
           "Before IGO, Priya managed large integration projects for port operators.",
    "focus_areas": "Delivery\nProgramme management", "projects": "Euromax Rotterdam\nLondon Gateway",
    "previous_roles": "Delivery Manager, Example Ports", "education": "MBA, Example University",
    "recognition": "", "linkedin_url": "", "photo_alt": "", "photo_x": "50", "photo_y": "35",
    "photo_zoom": "100", "slug": "", "seo_title": "", "seo_description": "", "legacy_urls": "", "pending": "",
    "sources": "", "sort_order": "60",
}


def portrait_png(width=900, height=1125, color=(18, 51, 110)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buf, "PNG")
    return buf.getvalue()


def post_profile(client, data=None, action="publish", path="/admin/leadership/new", image: bytes | None = None):
    payload = {**PROFILE, **(data or {}), "csrf_token": admin_csrf(client), "action": action}
    files = {"photo": ("portrait.png", image, "image/png")} if image is not None else None
    return client.post(path, data=payload, files=files)


def page_text(resp) -> str:
    return html.unescape(resp.text)


def profile_id(resp) -> int:
    assert resp.status_code == 303, resp.text[:2000]
    return int(resp.headers["location"].rsplit("/", 1)[1])


# --------------------------------------------------------------------------- public pages
def test_leadership_page_shows_seeded_profiles(client):
    resp = client.get("/leadership")
    assert resp.status_code == 200
    body = page_text(resp)
    for slug in SEEDED:
        assert f'href="/leadership/{slug}"' in body
    assert body.index("Rajan Rengarajan") < body.index("Suresh Kumar"), "founders come first"
    assert "Chief Information Security Officer" in body and "HR & Admin Manager" in body
    # Programmes are grouped across profiles: Euromax Rotterdam appears in four of them.
    euromax = re.search(r'programme__name">Euromax Rotterdam</span>.*?programme__names">([^<]+)<', body, re.S)
    assert euromax and euromax.group(1) == "Rajan, Jay, Venkadesh, Sugith"
    assert len(re.findall(r'class="programme"', body)) == 11


def test_profile_page_has_bio_facts_and_person_schema(client):
    resp = client.get("/leadership/vinitha-mohanakrishnan")
    body = page_text(resp)
    assert "<h1" in body and "Vinitha Mohanakrishnan" in body
    assert "CII Southern Region Young HR Manager Award" in body
    assert "PhD in Management (in progress)" in body
    data = [json.loads(m) for m in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', resp.text, re.S)]
    person = next(d for d in data if d.get("@type") == "Person")
    assert person["name"] == "Vinitha Mohanakrishnan" and person["jobTitle"] == "HR & Admin Manager"
    assert person["image"].startswith("https://igosolutions.eu/static/images/leadership/")
    assert "Meet the rest of the team" in body


def test_about_page_links_to_every_profile(client):
    body = client.get("/about").text
    for slug in SEEDED:
        assert f'href="/leadership/{slug}"' in body
    assert 'href="/leadership"' in body


def test_unknown_or_draft_profiles_are_404(client):
    assert client.get("/leadership/nobody").status_code == 404
    with session_scope() as db:
        rec = db.scalar(select(LeaderRecord).where(LeaderRecord.slug == "sugith"))
        rec.status = "draft"
        bump_content_version(db)
    get_repository().invalidate()
    assert client.get("/leadership/sugith").status_code == 404
    assert 'href="/leadership/sugith"' not in client.get("/leadership").text


def test_sitemap_lists_leadership(client):
    xml = client.get("/sitemap.xml").text
    assert "https://igosolutions.eu/leadership</loc>" in xml
    assert "https://igosolutions.eu/leadership/jay-pandya</loc>" in xml


def test_bundled_portraits_are_small_and_metadata_free(client):
    for slug in SEEDED:
        for suffix in ("", "-480"):
            resp = client.get(f"/static/images/leadership/{slug}{suffix}.webp")
            assert resp.status_code == 200 and resp.headers["content-type"] == "image/webp"
            assert len(resp.content) < 200 * 1024
            with Image.open(io.BytesIO(resp.content)) as im:
                assert not im.info.get("exif") and not im.info.get("xmp")
                assert abs(im.width / im.height - 0.8) < 0.01


def test_original_photos_are_not_public(client):
    for name in ("Vinitha.jpg", "Jay.jpg", "Viswanathan%20Gopalan.png"):
        assert client.get(f"/static/management_profile/{name}").status_code == 404


def test_portrait_framing_is_rendered_from_numbers_only(client):
    body = client.get("/leadership/jay-pandya").text
    assert 'style="--fx:50%;--fy:37%;--zoom:1.00"' in body


# --------------------------------------------------------------------------- admin and HR workflow
def test_hr_can_create_publish_and_trash_a_profile(hr_client, client):
    pid = profile_id(post_profile(hr_client, image=portrait_png()))
    public = page_text(client.get("/leadership/priya-raman"))
    assert "Priya Raman" in public and "Head of Delivery" in public
    assert 'href="/leadership/priya-raman"' in client.get("/leadership").text
    with session_scope() as db:
        rec = db.get(LeaderRecord, pid)
        assert rec.photo is not None and rec.photo.file_name.endswith(".webp")
        assert db.scalar(select(func.count()).select_from(AuditLog).where(
            AuditLog.entity_type == "leader", AuditLog.entity_id == pid)) == 1
    token = admin_csrf(hr_client)
    assert hr_client.post(f"/admin/leadership/{pid}/trash", data={"csrf_token": token}).status_code == 303
    assert client.get("/leadership/priya-raman").status_code == 404
    assert hr_client.post(f"/admin/leadership/{pid}/restore", data={"csrf_token": token}).status_code == 303
    assert client.get("/leadership/priya-raman").status_code == 200


def test_hr_dashboard_and_navigation_show_leadership(hr_client):
    page = hr_client.get("/admin").text
    assert 'href="/admin/leadership"' in page and "Leadership profiles" in page
    post_profile(hr_client)
    assert "Leadership: “Priya Raman” created" in html.unescape(hr_client.get("/admin").text)
    assert hr_client.get("/admin/leadership").status_code == 200
    assert hr_client.get("/admin/news").status_code == 403, "HR still can't manage news"


def test_draft_profile_is_private_until_published(admin_client, client):
    pid = profile_id(post_profile(admin_client, action="save"))
    assert client.get("/leadership/priya-raman").status_code == 404
    preview = admin_client.get(f"/admin/leadership/{pid}/preview")
    assert preview.status_code == 200 and "Preview" in preview.text and "noindex" in preview.text


def test_anonymous_users_cannot_preview_or_edit(client):
    with session_scope() as db:
        pid = db.scalar(select(LeaderRecord.id).where(LeaderRecord.slug == "jay-pandya"))
    for path in (f"/admin/leadership/{pid}", f"/admin/leadership/{pid}/preview", "/admin/leadership"):
        resp = client.get(path)
        assert resp.status_code == 303 and resp.headers["location"].startswith("/admin/login")


def test_editing_seeded_profile_and_renaming_keeps_old_address(admin_client, client):
    with session_scope() as db:
        rec = db.scalar(select(LeaderRecord).where(LeaderRecord.slug == "sugith"))
        pid = rec.id
    values = {**PROFILE, "name": "Sugith Kumar", "role": "Associate Vice President", "slug": "sugith-kumar",
              "summary": "Sugith leads IGO's testing practice, quality assurance and validation services."}
    resp = post_profile(admin_client, values, action="save", path=f"/admin/leadership/{pid}")
    assert resp.status_code == 303
    assert client.get("/leadership/sugith-kumar").status_code == 200
    old = client.get("/leadership/sugith")
    assert old.status_code == 301 and old.headers["location"] == "/leadership/sugith-kumar"


def test_replacing_and_removing_photos(admin_client, client):
    pid = profile_id(post_profile(admin_client, image=portrait_png()))
    with session_scope() as db:
        first = db.get(LeaderRecord, pid).photo.file_name
    media = get_settings().media_dir
    assert (media / first).exists()
    post_profile(admin_client, action="save", path=f"/admin/leadership/{pid}", image=portrait_png(color=(247, 130, 12)))
    assert not (media / first).exists(), "the replaced photo is deleted"
    post_profile(admin_client, {"remove_photo": "1"}, action="save", path=f"/admin/leadership/{pid}")
    with session_scope() as db:
        assert db.get(LeaderRecord, pid).photo is None
        assert db.scalar(select(func.count()).select_from(MediaFile)) == 0
    body = client.get("/leadership/priya-raman").text
    assert "portrait__initials" in body and ">PR<" in body


def test_removing_a_bundled_photo_shows_initials(admin_client, client):
    with session_scope() as db:
        pid = db.scalar(select(LeaderRecord.id).where(LeaderRecord.slug == "jay-pandya"))
    values = {**PROFILE, "name": "Jay Pandya", "role": "Founder", "team": "founders", "slug": "jay-pandya",
              "remove_photo": "1"}
    assert post_profile(admin_client, values, action="save", path=f"/admin/leadership/{pid}").status_code == 303
    assert "/static/images/leadership/jay-pandya" not in client.get("/leadership/jay-pandya").text


def test_permanent_delete_removes_uploaded_photo(admin_client):
    pid = profile_id(post_profile(admin_client, image=portrait_png()))
    token = admin_csrf(admin_client)
    admin_client.post(f"/admin/leadership/{pid}/trash", data={"csrf_token": token})
    assert admin_client.post(f"/admin/leadership/{pid}/delete", data={"csrf_token": token}).status_code == 303
    with session_scope() as db:
        assert db.get(LeaderRecord, pid) is None
        assert db.scalar(select(func.count()).select_from(MediaFile)) == 0
    assert not any(get_settings().media_dir.iterdir())


def test_deleted_profiles_are_not_reseeded(admin_client):
    token = admin_csrf(admin_client)
    with session_scope() as db:
        ids = db.scalars(select(LeaderRecord.id)).all()
    for pid in ids:
        admin_client.post(f"/admin/leadership/{pid}/trash", data={"csrf_token": token})
        admin_client.post(f"/admin/leadership/{pid}/delete", data={"csrf_token": token})
    with session_scope() as db:
        assert seed_if_empty(db)["leaders"] == 0
        assert db.scalar(select(func.count()).select_from(LeaderRecord)) == 0


def test_slug_must_be_unique(admin_client):
    resp = post_profile(admin_client, {"slug": "jay-pandya"})
    assert resp.status_code == 422 and "already uses this web address" in page_text(resp)


def test_profile_cap(admin_client, monkeypatch):
    monkeypatch.setattr(routes_leadership, "MAX_PROFILES", 7)
    resp = post_profile(admin_client)
    assert resp.status_code == 422 and "at most 7 profiles" in page_text(resp)


def test_upload_size_limit_applies_to_profile_photos(admin_client):
    big = b"x" * (get_settings().upload_max_bytes + 2 * 1024 * 1024)
    resp = admin_client.post("/admin/leadership/new", files={"photo": ("p.png", big, "image/png")},
                             data={"csrf_token": admin_csrf(admin_client)})
    assert resp.status_code == 413


def test_non_image_upload_rejected(admin_client):
    resp = admin_client.post("/admin/leadership/new", data={**PROFILE, "csrf_token": admin_csrf(admin_client),
                                                             "action": "publish"},
                             files={"photo": ("shell.png", b"<?php system($_GET['c']); ?>", "image/png")})
    assert resp.status_code == 422 and "isn't a supported image" in page_text(resp)


def test_only_one_file_accepted(admin_client):
    resp = admin_client.post("/admin/leadership/new", data={"csrf_token": admin_csrf(admin_client)},
                             files=[("photo", ("a.png", portrait_png(), "image/png")),
                                    ("photo", ("b.png", portrait_png(), "image/png"))])
    assert resp.status_code == 400


# --------------------------------------------------------------------------- validation
@pytest.mark.parametrize("field,value,message", [
    ("name", "Priya2 Raman", "Use letters only"),
    ("name", "<script>alert(1)</script>", "Use letters only"),
    ("name", "Priya https://evil.example", "Use letters only"),
    ("name", "P", "too short"),
    ("role", "Head of Delivery <b>", "Use letters, numbers"),
    ("role", "{{ 7*7 }}", "Use letters, numbers"),
    ("team", "board", "choose where the profile appears"),
    ("summary", "Too short.", "too short"),
    ("summary", "Priya leads delivery <img src=x onerror=alert(1)> for terminal automation programmes.", "plain text"),
    ("bio", "Short bio.", "too short"),
    ("bio", "A" * 120 + " <iframe src=//evil.example></iframe>", "plain text"),
    ("bio", "A" * 120 + " &lt;script&gt;", "plain text"),
    ("bio", "\n\n".join(["Paragraph text long enough."] * 21), "at most 20 paragraphs"),
    ("focus_areas", "\n".join(f"Area {i}" for i in range(9)), "at most 8 focus areas"),
    ("focus_areas", "x" * 61, "at most 60 characters"),
    ("projects", "<b>Euromax</b>", "plain text"),
    ("education", "\n".join(f"Degree {i}" for i in range(11)), "at most 10 education entries"),
    ("linkedin_url", "javascript:alert(1)", "LinkedIn profile address"),
    ("linkedin_url", "http://www.linkedin.com/in/priya", "LinkedIn profile address"),
    ("linkedin_url", "https://evil.example/in/priya", "LinkedIn profile address"),
    ("linkedin_url", "https://linkedin.com.evil.example/in/priya", "LinkedIn profile address"),
    ("linkedin_url", "https://user:pw@www.linkedin.com/in/priya", "LinkedIn profile address"),
    ("linkedin_url", "https://www.linkedin.com:8443/in/priya", "LinkedIn profile address"),
    ("linkedin_url", "https://www.linkedin.com/company/igo", "LinkedIn profile address"),
    ("photo_x", "101", "from 0 to 100"),
    ("photo_y", "-5", "from 0 to 100"),
    ("photo_zoom", "99", "from 100 to 250"),
    ("photo_zoom", "1e9", "whole number"),
    ("photo_alt", "<b>Portrait</b>", "plain text"),
    ("sort_order", "99999999999", "from 0 to 9999"),
    ("legacy_urls", "/admin/login", "can't be used as an old address"),
    ("slug", "../../etc", "lowercase letters"),
])
def test_profile_validation(admin_client, field, value, message):
    resp = post_profile(admin_client, {field: value})
    assert resp.status_code == 422, f"{field}={value!r} was accepted"
    assert message in page_text(resp)
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(LeaderRecord).where(LeaderRecord.name == "Priya Raman")) == 0


def test_names_from_any_alphabet_are_accepted(admin_client, client):
    resp = post_profile(admin_client, {"name": "Seán O’Brien-Kärkkäinen", "slug": "sean-obrien"})
    assert resp.status_code == 303
    assert "Seán O’Brien-Kärkkäinen" in page_text(client.get("/leadership/sean-obrien"))
    assert post_profile(admin_client, {"name": "வெங்கடேஷ்", "slug": "venkadesh-tamil"}).status_code == 303


def test_linkedin_link_is_normalised_and_safe(admin_client, client):
    post_profile(admin_client, {"linkedin_url": "https://in.linkedin.com/in/priya-raman/"})
    body = client.get("/leadership/priya-raman").text
    assert 'href="https://www.linkedin.com/in/priya-raman" target="_blank" rel="noopener noreferrer"' in body


def test_invisible_and_direction_changing_characters_are_removed(admin_client):
    sneaky = "Priya‮ Raman\u0000"
    assert post_profile(admin_client, {"name": sneaky, "summary": PROFILE["summary"] + "⁦﻿"}).status_code == 303
    with session_scope() as db:
        rec = db.scalar(select(LeaderRecord).where(LeaderRecord.slug == "priya-raman"))
        assert rec.name == "Priya Raman" and "⁦" not in rec.summary and "﻿" not in rec.summary


def test_csrf_and_permissions(client, hr_client):
    assert hr_client.post("/admin/leadership/new", data={**PROFILE, "action": "publish"}).status_code == 400
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(LeaderRecord).where(LeaderRecord.name == "Priya Raman")) == 0


def test_mass_assignment_is_ignored(admin_client):
    """Fields that aren't on the form (owner, bundled photo path, timestamps) can't be set."""
    pid = profile_id(post_profile(admin_client, {"photo_static": "../../app/config", "created_by": "999",
                                                 "deleted_at": "2020-01-01", "id": "1"}))
    with session_scope() as db:
        rec = db.get(LeaderRecord, pid)
        assert rec.photo_static is None and rec.deleted_at is None and rec.created_by != 999 and rec.id == pid


# --------------------------------------------------------------------------- defence in depth (bad data in the DB)
def test_bad_database_values_are_neutralised(client):
    with session_scope() as db:
        rec = db.scalar(select(LeaderRecord).where(LeaderRecord.slug == "jay-pandya"))
        rec.linkedin_url = "javascript:alert(document.cookie)"
        rec.photo_static = "../../../app/config"
        rec.photo_x, rec.photo_y, rec.photo_zoom = 900, -40, 9000
        rec.summary = 'Founder <script>alert("x")</script> of IGO, with a long enough summary.'
        bump_content_version(db)
    get_repository().invalidate()
    body = client.get("/leadership/jay-pandya").text
    assert "javascript:" not in body
    assert "app/config" not in body
    assert 'style="--fx:100%;--fy:0%;--zoom:2.50"' in body
    assert '<script>alert("x")</script>' not in body and "&lt;script&gt;" in body


# --------------------------------------------------------------------------- helpers
@pytest.mark.parametrize("value,ok", [("Jay Pandya", True), ("Seán O’Brien", True), ("J. R. R. Tolkien", True),
                                      ("Venkadesh S.", True), ("வெங்கடேஷ்", True), ("Priya2", False),
                                      ("<b>", False), ("-Jay", False), ("Jay_Pandya", False), ("", False)])
def test_is_person_name(value, ok):
    assert is_person_name(value) is ok


@pytest.mark.parametrize("value,ok", [("HR & Admin Manager", True), ("Vice President (Delivery)", True),
                                      ("CTO / Co-founder", True), ("Head of <b>", False), ("{{ x }}", False),
                                      ("Role_1", False)])
def test_is_job_title(value, ok):
    assert is_job_title(value) is ok


def test_linkedin_profile_url():
    assert linkedin_profile_url("https://www.linkedin.com/in/jay-pandya/") == "https://www.linkedin.com/in/jay-pandya"
    assert linkedin_profile_url("https://uk.linkedin.com/in/jay?trk=x#y") == "https://www.linkedin.com/in/jay"
    for bad in ("https://www.linkedin.com/in/ja", "https://www.linkedin.com/in/a b", "ftp://www.linkedin.com/in/jay",
                "https://www.linkedin.com/in/jay/../../x", "https://xlinkedin.com/in/jay", "//www.linkedin.com/in/jay"):
        assert linkedin_profile_url(bad) is None, bad


def test_clean_text_keeps_real_text():
    assert clean_text("Line one\r\nLine two\tTabbed") == "Line one\nLine two\tTabbed"
    assert clean_text("ன்‍") == "ன்‍", "joiners used by Indic scripts are kept"
    assert clean_text("a‮b\u0007c d") == "abc\nd"
