"""Pydantic models describing the JSON content files in app/content/.

Every record carries enough metadata (legacy URL, sources, pending items) for the
content-verification report to be generated from the same data the site renders.
"""

from __future__ import annotations

import datetime as dt
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SourceRef(Model):
    label: str
    url: str | None = None


class Seo(Model):
    title: str | None = None
    description: str = Field(min_length=50, max_length=170)


class Feature(Model):
    title: str
    text: str | None = None
    icon: str | None = None
    related: list[str] = []  # product slugs, rendered as links


class Metric(Model):
    value: float
    label: str
    prefix: str = ""
    suffix: str = ""
    display: str | None = None  # e.g. "75–80%" for ranges; counters animate to `value`
    decimals: int = 0
    source: str


class Pending(Model):
    """A known content gap, rendered as a placeholder in review mode."""

    item: str
    detail: str | None = None


class ContentItem(Model):
    slug: str
    order: int = 0
    published: bool = True
    legacy_urls: list[str] = []
    sources: list[SourceRef] = []
    pending: list[Pending] = []
    review_notes: list[str] = []
    seo: Seo

    @field_validator("slug")
    @classmethod
    def _valid_slug(cls, v: str) -> str:
        if not SLUG_RE.match(v):
            raise ValueError(f"invalid slug {v!r}")
        return v


# --------------------------------------------------------------------------- services
class Service(ContentItem):
    title: str
    icon: str
    summary: str = Field(max_length=180)
    intro: str
    capabilities: list[Feature] = Field(min_length=1)
    approach: str | None = None
    lifecycle: list[Feature] = []
    related_products: list[str] = []
    related_services: list[str] = []
    cta: str = "Discuss your requirements with the IGO team."


# --------------------------------------------------------------------------- products
class ReportGroup(Model):
    title: str
    reports: list[str]


class ComparisonRow(Model):
    feature: str
    before: str
    after: str


class GainGroup(Model):
    title: str
    items: list[str]


class Product(ContentItem):
    name: str
    category: str
    icon: str
    tagline: str
    summary: str = Field(max_length=200)
    intro: str
    capabilities: list[str] = Field(min_length=1)
    metrics: list[Metric] = []
    challenges: list[str] = []
    highlights: list[Feature] = []        # brochure "Benefits in one glance"
    value: list[Feature] = []             # brochure "Value proposition" / "Value to business"
    why: list[Feature] = []               # brochure "Why <product>?"
    at_a_glance: list[Feature] = []
    report_groups: list[ReportGroup] = []
    comparison: list[ComparisonRow] = []
    gains: list[GainGroup] = []
    modules: list[str] = []
    testing_types: list[str] = []
    target_users: str | None = None
    related_products: list[str] = []
    related_services: list[str] = []


# --------------------------------------------------------------------------- careers
class Job(ContentItem):
    title: str
    summary: str
    location: str | None = None
    employment_type: str | None = None
    experience: str | None = None
    skills: list[str] = []
    skills_note: str | None = None
    responsibilities: list[str] = []
    status: Literal["open", "closed", "unverified"] = "unverified"
    closing_date: dt.date | None = None
    date_posted: dt.date | None = None


# --------------------------------------------------------------------------- news
class NewsArticle(ContentItem):
    title: str
    category: Literal["Announcement", "Industry coverage", "Company news"]
    date: dt.date | None = None
    date_precision: Literal["day", "month", "unknown"] = "day"
    summary: str
    body: list[str] = Field(min_length=1)
    topics: list[str] = []
    modules: list[str] = []
    rights_note: str | None = None
    related: list[str] = []
    related_products: list[str] = []
    cover_image: str | None = None        # URL of the large WebP
    cover_image_small: str | None = None  # URL of the 800px WebP
    cover_width: int | None = None
    cover_height: int | None = None
    cover_alt: str | None = None


class Tender(ContentItem):
    title: str
    published_on: dt.date
    deadline: dt.date | None = None
    status: Literal["open", "closed", "unverified"] = "unverified"
    location: str
    description: str
    documents: list[SourceRef] = []
    contact: str | None = None


# --------------------------------------------------------------------------- pages
class Office(Model):
    key: str
    region: str
    label: str
    lines: list[str]
    country: str
    lat: float
    lon: float
    primary: bool = False  # used for structured data; not labelled as HQ
    map_url: str | None = None
    note: str | None = None


class Place(Model):
    name: str
    lat: float
    lon: float


class LeaderProfile(ContentItem):
    """Leadership profile (database-managed). Rendered on /about and /leadership."""

    name: str
    role: str
    team: Literal["founders", "leadership"]
    team_label: str
    summary: str
    bio: list[str] = Field(min_length=1)
    focus_areas: list[str] = []
    projects: list[str] = []
    previous_roles: list[str] = []
    education: list[str] = []
    recognition: list[str] = []
    linkedin_url: str | None = None
    photo: str | None = None            # large image URL
    photo_small: str | None = None      # ~480-800 px wide
    photo_srcset: str | None = None
    photo_width: int | None = None
    photo_height: int | None = None
    photo_alt: str = ""
    photo_x: int = Field(50, ge=0, le=100)
    photo_y: int = Field(30, ge=0, le=100)
    photo_zoom: int = Field(100, ge=100, le=250)

    @property
    def first_name(self) -> str:
        return self.name.split()[0]

    @property
    def photo_style(self) -> str:
        """CSS custom properties for the portrait frame. Built from validated integers only."""
        return f"--fx:{self.photo_x}%;--fy:{self.photo_y}%;--zoom:{self.photo_zoom / 100:.2f}"


class Milestone(Model):
    date_label: str
    title: str
    text: str
    link: str | None = None
    placeholder: bool = False


class Section(Model):
    eyebrow: str | None = None
    title: str
    lead: str | None = None
    items: list[Feature] = []


class Hero(Model):
    eyebrow: str
    title: str
    lead: str
    proposed_copy: bool = False


class Site(Model):
    name: str
    legal_name: str
    description: str
    email: str
    careers_email: str
    phone: str
    phone_href: str
    offices: list[Office]
    delivery_countries: list[Place]
    industries: list[Feature]
    legacy_site: str


class HomePage(Model):
    seo: Seo
    hero: Hero
    about: Section
    stats: list[Metric]
    stat_note: str | None = None
    domains: Section
    innovation: Section
    tools: list[str]
    collaboration: Section
    cta: Section


class AboutPage(Model):
    seo: Seo
    hero: Hero
    intro: list[str]
    stats: list[Metric]
    values: list[Feature]
    differentiators: list[Feature]
    milestones: list[Milestone]


class SimplePage(Model):
    """Generic page: hero + ordered sections (customers, partners, careers, etc.)."""

    seo: Seo
    hero: Hero
    sections: list[Section] = []
    pending: list[Pending] = []


class Certificate(Model):
    name: str
    standard: str
    holder: str
    registration_number: str
    initial_certification: dt.date
    valid_until: dt.date
    legacy_url: str
    file: str | None = None
    note: str


class Document(Model):
    slug: str
    title: str
    description: str
    file: str | None = None
    pages: int | None = None
    size_label: str | None = None
    legacy_url: str | None = None
    pending: bool = False


class ResourcesPage(Model):
    seo: Seo
    hero: Hero
    brochure_seo: Seo
    certifications_seo: Seo
    brochure_contents: list[Feature]
    certificate: Certificate
    documents: list[Document]


class Pages(Model):
    site: Site
    home: HomePage
    about: AboutPage
    customers: SimplePage
    partners: SimplePage
    contact: SimplePage
    careers: SimplePage
    news: SimplePage
    leadership: SimplePage
    services: SimplePage
    products: SimplePage
    tenders: SimplePage
    resources: ResourcesPage
    privacy: SimplePage
