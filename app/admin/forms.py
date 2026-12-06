"""Admin form parsing and validation with plain-language error messages.

Lists (skills, topics, …) are edited as "one item per line" text areas, which is the
simplest reliable UI for non-technical editors and works without JavaScript.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date

from starlette.datastructures import FormData

from app.models import LEADER_TEAMS
from app.redirects import protected_path_reason
from app.validation import clean_text, is_job_title, is_person_name, linkedin_profile_url

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
NEWS_CATEGORIES = ["Announcement", "Company news", "Industry coverage"]
DATE_PRECISIONS = {"day": "Exact date", "month": "Month and year only", "unknown": "Date not known"}
EMPLOYMENT_TYPES = ["Full-time", "Part-time", "Contract", "Internship"]
VACANCY_STATUSES = {"open": "Open: accepting applications", "closed": "Closed",
                    "unverified": "To be confirmed"}


def slugify(text: str, max_len: int = 80) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return text[:max_len].rstrip("-")


def text(form: FormData, name: str) -> str:
    """A trimmed text field with control and direction-changing characters removed."""
    value = form.get(name)
    return clean_text(value).strip() if isinstance(value, str) else ""


def lines(value: str, max_items: int = 50, max_len: int = 300) -> list[str]:
    seen, out = set(), []
    for raw in value.replace("\r\n", "\n").split("\n"):
        item = " ".join(raw.split()).lstrip("•-* ").strip()
        if item and item.lower() not in seen:
            seen.add(item.lower())
            out.append(item[:max_len])
    return out[:max_items]


def pending_from_text(value: str) -> list[dict]:
    out = []
    for line in lines(value):
        item, _, detail = line.partition(":")
        out.append({"item": item.strip(), "detail": detail.strip() or None})
    return out


def pending_to_text(items: list[dict]) -> str:
    return "\n".join(f"{p['item']}: {p['detail']}" if p.get("detail") else p["item"] for p in items or [])


def sources_from_text(value: str) -> list[dict]:
    out = []
    for line in lines(value):
        label, _, url = line.partition("|")
        url = url.strip()
        out.append({"label": label.strip(), "url": url if url.startswith(("https://", "http://")) else None})
    return out


def sources_to_text(items: list[dict]) -> str:
    return "\n".join(f"{s['label']} | {s['url']}" if s.get("url") else s["label"] for s in items or [])


@dataclass
class FormResult:
    data: dict = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors


def _length(res: FormResult, name: str, value: str, label: str, min_len: int, max_len: int,
            required: bool = True) -> None:
    if not value:
        if required:
            res.errors[name] = f"Please enter the {label}."
        return
    if len(value) < min_len:
        res.errors[name] = f"The {label} is too short (at least {min_len} characters)."
    elif len(value) > max_len:
        res.errors[name] = f"The {label} is too long (at most {max_len} characters)."


def _whole_number(res: FormResult, form: FormData, name: str, default: int, low: int, high: int) -> int:
    """Integer within [low, high]; out-of-range numbers would otherwise overflow the database column."""
    raw = text(form, name)
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        res.errors[name] = "Please enter a whole number."
        return default
    if not low <= value <= high:
        res.errors[name] = f"Please enter a number from {low} to {high}."
        return default
    return value


def _date(res: FormResult, name: str, value: str, label: str) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        res.errors[name] = f"Please enter a valid {label} (for example 2026-11-16)."
        return None


def _common(res: FormResult, form: FormData, title: str, live_paths: set[str] | frozenset = frozenset()) -> None:
    slug = text(form, "slug").lower() or slugify(title)
    if not slug:
        res.errors["slug"] = "Please enter a web address (letters, numbers and hyphens)."
    elif not SLUG_RE.match(slug) or len(slug) > 120:
        res.errors["slug"] = "Use only lowercase letters, numbers and single hyphens, e.g. java-developer."
    res.data["slug"] = slug

    seo_title = text(form, "seo_title")
    if len(seo_title) > 120:
        res.errors["seo_title"] = "Keep the search title under 70 characters if possible (maximum 120)."
    seo_desc = " ".join(text(form, "seo_description").split())
    if seo_desc and not 50 <= len(seo_desc) <= 160:
        res.errors["seo_description"] = "The search description should be 50–160 characters, or leave it empty."
    res.data.update(seo_title=seo_title or None, seo_description=seo_desc or None)

    legacy = lines(text(form, "legacy_urls"))
    bad = [u for u in legacy if not u.startswith("/") or u.startswith("//") or "\\" in u or len(u) > 200]
    if bad:
        res.errors["legacy_urls"] = "Old addresses must start with a single “/”, e.g. /JAVA.html."
    else:
        own = f"/{res.data.get('slug', '')}"
        for u in legacy:
            reason = protected_path_reason(u, {p for p in live_paths if not p.endswith(own)})
            if reason:
                res.errors["legacy_urls"] = f"“{u}” can't be used as an old address because it is {reason}."
                break
    res.data["legacy_urls"] = legacy
    res.data["pending"] = pending_from_text(text(form, "pending"))
    res.data["sources"] = sources_from_text(text(form, "sources"))
    res.data["sort_order"] = _whole_number(res, form, "sort_order", 0, 0, 9999)


def parse_news(form: FormData, product_slugs: set[str], news_slugs: set[str],
               live_paths: set[str] | frozenset = frozenset()) -> FormResult:
    res = FormResult()
    title = " ".join(text(form, "title").split())
    _length(res, "title", title, "title", 3, 200)
    category = text(form, "category")
    if category not in NEWS_CATEGORIES:
        res.errors["category"] = "Please choose a category."
    article_date = _date(res, "article_date", text(form, "article_date"), "publication date")
    precision = text(form, "date_precision") or "day"
    if precision not in DATE_PRECISIONS:
        precision = "day"
    if article_date is None:
        precision = "unknown"
    summary = " ".join(text(form, "summary").split())
    _length(res, "summary", summary, "summary", 40, 400)
    body = text(form, "body").replace("\r\n", "\n")
    _length(res, "body", body, "article text", 20, 20000)
    rights_note = text(form, "rights_note")
    _length(res, "rights_note", rights_note, "rights note", 0, 1000, required=False)
    cover_alt = " ".join(text(form, "cover_alt").split())
    _length(res, "cover_alt", cover_alt, "image description", 0, 200, required=False)
    related_products = [s for s in form.getlist("related_products") if s in product_slugs]
    related_news = [s for s in form.getlist("related_news") if s in news_slugs]
    res.data.update(
        title=title, category=category, article_date=article_date, date_precision=precision,
        summary=summary, body=body, topics=lines(text(form, "topics")), modules=lines(text(form, "modules")),
        rights_note=rights_note or None, cover_alt=cover_alt or None,
        related_products=related_products, related_news=related_news,
        remove_cover=form.get("remove_cover") == "1",
    )
    _common(res, form, title, live_paths)
    return res


def parse_job(form: FormData, live_paths: set[str] | frozenset = frozenset()) -> FormResult:
    res = FormResult()
    title = " ".join(text(form, "title").split())
    _length(res, "title", title, "job title", 2, 160)
    summary = " ".join(text(form, "summary").split())
    _length(res, "summary", summary, "summary", 20, 600)
    location = " ".join(text(form, "location").split())
    _length(res, "location", location, "location", 2, 120, required=False)
    employment_type = text(form, "employment_type")
    if employment_type and employment_type not in EMPLOYMENT_TYPES:
        res.errors["employment_type"] = "Please choose an employment type from the list."
    experience = " ".join(text(form, "experience").split())
    _length(res, "experience", experience, "experience", 1, 60, required=False)
    vacancy_status = text(form, "vacancy_status") or "unverified"
    if vacancy_status not in VACANCY_STATUSES:
        res.errors["vacancy_status"] = "Please choose the vacancy status."
    closing_date = _date(res, "closing_date", text(form, "closing_date"), "closing date")
    if vacancy_status == "open" and closing_date and closing_date < date.today():
        res.errors["closing_date"] = "The closing date is in the past. Change it, or mark the vacancy as closed."
    skills_note = text(form, "skills_note")
    _length(res, "skills_note", skills_note, "skills note", 0, 600, required=False)
    res.data.update(
        title=title, summary=summary, location=location or None, employment_type=employment_type or None,
        experience=experience or None, vacancy_status=vacancy_status, closing_date=closing_date,
        skills=lines(text(form, "skills"), max_len=80), skills_note=skills_note or None,
        responsibilities=lines(text(form, "responsibilities")),
    )
    _common(res, form, title, live_paths)
    return res


# --------------------------------------------------------------------------- leadership
MARKUP_RE = re.compile(r"<\s*/?\s*[a-zA-Z!?]|&(?:#\d+|#x[0-9a-fA-F]+|[a-zA-Z]{2,8});")
LEADER_LISTS = {
    # field: (label, max items, max characters per item)
    "focus_areas": ("focus areas", 8, 60),
    "projects": ("terminal and automation programmes", 20, 100),
    "previous_roles": ("previous roles", 10, 160),
    "education": ("education entries", 10, 160),
    "recognition": ("awards and recognition", 10, 160),
}
MAX_BIO_PARAGRAPHS = 20


def _plain(res: FormResult, name: str, value: str, label: str) -> None:
    """Plain text only. Output is always escaped, but markup in a profile is never intended."""
    if name not in res.errors and MARKUP_RE.search(value):
        res.errors[name] = f"The {label} must be plain text. Remove HTML tags or codes such as <b> or &amp;nbsp;."


def _list_field(res: FormResult, form: FormData, name: str) -> list[str]:
    label, max_items, max_len = LEADER_LISTS[name]
    raw = text(form, name)
    items = lines(raw, max_items=1000, max_len=10_000)
    if len(items) > max_items:
        res.errors[name] = f"Please list at most {max_items} {label} (one per line)."
    elif any(len(i) > max_len for i in items):
        res.errors[name] = f"Each line of {label} can be at most {max_len} characters."
    _plain(res, name, raw, label)
    return items[:max_items]


def parse_leader(form: FormData, live_paths: set[str] | frozenset = frozenset()) -> FormResult:
    res = FormResult()
    name = " ".join(text(form, "name").split())
    _length(res, "name", name, "name", 2, 120)
    if name and "name" not in res.errors and not is_person_name(name):
        res.errors["name"] = "Use letters only, with spaces, hyphens, apostrophes or full stops (e.g. Jay Pandya)."
    role = " ".join(text(form, "role").split())
    _length(res, "role", role, "job title", 2, 120)
    if role and "role" not in res.errors and not is_job_title(role):
        res.errors["role"] = "Use letters, numbers, spaces and & , . ' ( ) / - only (e.g. HR & Admin Manager)."
    team = text(form, "team")
    if team not in LEADER_TEAMS:
        res.errors["team"] = "Please choose where the profile appears."
    summary = " ".join(text(form, "summary").split())
    _length(res, "summary", summary, "short introduction", 40, 320)
    _plain(res, "summary", summary, "short introduction")
    bio = text(form, "bio")
    _length(res, "bio", bio, "biography", 100, 8000)
    _plain(res, "bio", bio, "biography")
    if "bio" not in res.errors and len([p for p in re.split(r"\n\s*\n", bio) if p.strip()]) > MAX_BIO_PARAGRAPHS:
        res.errors["bio"] = f"Please keep the biography to at most {MAX_BIO_PARAGRAPHS} paragraphs."
    lists = {key: _list_field(res, form, key) for key in LEADER_LISTS}

    raw_link = text(form, "linkedin_url")
    linkedin = linkedin_profile_url(raw_link) if raw_link else None
    if raw_link and linkedin is None:
        res.errors["linkedin_url"] = ("Enter a LinkedIn profile address starting with https://, "
                                      "e.g. https://www.linkedin.com/in/jay-pandya.")
    photo_alt = " ".join(text(form, "photo_alt").split())
    _length(res, "photo_alt", photo_alt, "photo description", 0, 200, required=False)
    _plain(res, "photo_alt", photo_alt, "photo description")

    res.data.update(
        name=name, role=role, team=team, summary=summary, bio=bio.replace("\r\n", "\n"), linkedin_url=linkedin,
        photo_alt=photo_alt or None, remove_photo=form.get("remove_photo") == "1",
        photo_x=_whole_number(res, form, "photo_x", 50, 0, 100),
        photo_y=_whole_number(res, form, "photo_y", 30, 0, 100),
        photo_zoom=_whole_number(res, form, "photo_zoom", 100, 100, 250),
        **lists,
    )
    _common(res, form, name, live_paths)
    return res
