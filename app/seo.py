"""Page metadata, breadcrumbs and schema.org structured data."""

from __future__ import annotations

from dataclasses import dataclass, field

from app.config import get_settings
import datetime as dt
from html import escape

from app.schemas.content import Job, LeaderProfile, NewsArticle, Product, Service, Site
from app.templating import static_url

DEFAULT_OG_IMAGE = "images/branding/og-default.jpg"


@dataclass
class PageMeta:
    title: str
    description: str
    path: str
    og_type: str = "website"
    image: str = DEFAULT_OG_IMAGE
    noindex: bool = False
    breadcrumbs: list[tuple[str, str]] = field(default_factory=list)
    json_ld: list[dict] = field(default_factory=list)
    nav_key: str = ""

    @property
    def full_title(self) -> str:
        return self.title if "IGO Solutions" in self.title else f"{self.title} | IGO Solutions"

    @property
    def canonical(self) -> str:
        return absolute(self.path)

    @property
    def image_url(self) -> str:
        return absolute(static_url(self.image))

    def all_json_ld(self) -> list[dict]:
        data = list(self.json_ld)
        if self.breadcrumbs:
            data.append(breadcrumb_ld(self.breadcrumbs))
        return data


def absolute(path: str) -> str:
    return get_settings().site_url + (path if path.startswith("/") else "/" + path)


def crumbs(*items: tuple[str, str]) -> list[tuple[str, str]]:
    return [("Home", "/"), *items]


def breadcrumb_ld(items: list[tuple[str, str]]) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": i, "name": name, "item": absolute(path)}
            for i, (name, path) in enumerate(items, start=1)
        ],
    }


def organization_ld(site: Site) -> dict:
    hq = next((o for o in site.offices if o.primary), site.offices[0])
    return {
        "@context": "https://schema.org",
        "@type": "Organization",
        "@id": absolute("/#organization"),
        "name": site.name,
        "legalName": site.legal_name,
        "url": absolute("/"),
        "logo": absolute(static_url("images/branding/igo-emblem-512.png")),
        "email": site.email,
        "telephone": site.phone,
        "description": site.description,
        "address": {
            "@type": "PostalAddress",
            "streetAddress": ", ".join(hq.lines[:-1]),
            "addressLocality": hq.label,
            "addressCountry": hq.country,
        },
    }


def website_ld(site: Site) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "@id": absolute("/#website"),
        "name": site.name,
        "url": absolute("/"),
        "publisher": {"@id": absolute("/#organization")},
    }


def service_ld(service: Service) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "Service",
        "name": service.title,
        "description": service.seo.description,
        "provider": {"@id": absolute("/#organization")},
        "url": absolute(f"/services/{service.slug}"),
        "areaServed": "Worldwide",
    }


def product_ld(product: Product) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "SoftwareApplication",
        "name": product.name,
        "description": product.seo.description,
        "applicationCategory": "BusinessApplication",
        "url": absolute(f"/products/{product.slug}"),
        "publisher": {"@id": absolute("/#organization")},
    }


def article_ld(article: NewsArticle) -> dict:
    data = {
        "@context": "https://schema.org",
        "@type": "NewsArticle",
        "headline": article.title,
        "description": article.seo.description,
        "url": absolute(f"/news/{article.slug}"),
        "image": [absolute(static_url(DEFAULT_OG_IMAGE))],
        "publisher": {"@id": absolute("/#organization")},
        "author": {"@id": absolute("/#organization")},
    }
    if article.date and article.date_precision == "day":
        data["datePublished"] = article.date.isoformat()
    return data


def person_ld(leader: LeaderProfile) -> dict:
    data = {
        "@context": "https://schema.org",
        "@type": "Person",
        "name": leader.name,
        "jobTitle": leader.role,
        "description": leader.seo.description,
        "url": absolute(f"/leadership/{leader.slug}"),
        "worksFor": {"@id": absolute("/#organization")},
    }
    if leader.photo:
        data["image"] = leader.photo if leader.photo.startswith("https://") else absolute(leader.photo)
    if leader.linkedin_url:
        data["sameAs"] = [leader.linkedin_url]
    return data


EMPLOYMENT_TYPES = {"Full-time": "FULL_TIME", "Part-time": "PART_TIME", "Contract": "CONTRACTOR",
                    "Internship": "INTERN"}


def job_posting_ld(job: Job, site: Site) -> dict | None:
    """schema.org JobPosting, only for vacancies that are open and not past their closing date."""
    today = dt.date.today()
    if job.status != "open" or (job.closing_date and job.closing_date < today):
        return None
    parts = [f"<p>{escape(job.summary)}</p>"]
    if job.responsibilities:
        parts.append("<p>Responsibilities:</p><ul>" + "".join(f"<li>{escape(r)}</li>" for r in job.responsibilities) + "</ul>")
    if job.skills:
        parts.append("<p>Skills:</p><ul>" + "".join(f"<li>{escape(s)}</li>" for s in job.skills) + "</ul>")
    data = {
        "@context": "https://schema.org",
        "@type": "JobPosting",
        "title": job.title,
        "description": "".join(parts),
        "datePosted": (job.date_posted or today).isoformat(),
        "url": absolute(f"/careers/{job.slug}"),
        "hiringOrganization": {"@type": "Organization", "name": site.name, "sameAs": absolute("/"),
                               "logo": absolute(static_url("images/branding/igo-emblem-512.png"))},
        "directApply": False,
    }
    if job.closing_date:
        data["validThrough"] = f"{job.closing_date.isoformat()}T23:59:59"
    if job.employment_type in EMPLOYMENT_TYPES:
        data["employmentType"] = EMPLOYMENT_TYPES[job.employment_type]
    if job.location:
        bits = [b.strip() for b in job.location.split(",") if b.strip()]
        data["jobLocation"] = {"@type": "Place", "address": {
            "@type": "PostalAddress", "addressLocality": bits[0], "addressCountry": bits[-1]}}
    return data
