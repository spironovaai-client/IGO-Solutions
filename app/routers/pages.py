"""Top-level pages: home, about, customers, partners, tenders, resources, privacy."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Request

from app.dependencies import render, repo
from app.seo import PageMeta, crumbs

router = APIRouter()


@router.get("/", name="home")
async def home(request: Request):
    content = repo()
    page = content.pages.home
    meta = PageMeta(title=page.seo.title or "IGO Solutions", description=page.seo.description,
                    path="/", nav_key="home")
    return render(
        request, "index.html", meta,
        page=page,
        services=content.services.published(),
        products=content.products.published(),
        news=content.latest_news(3),
        tenders=content.tenders.published(),
    )


@router.get("/about", name="about")
async def about(request: Request):
    content = repo()
    page = content.pages.about
    meta = PageMeta(title=page.seo.title or "About IGO", description=page.seo.description,
                    path="/about", breadcrumbs=crumbs(("About", "/about")), nav_key="about")
    site = content.pages.site
    globe_data = {
        "offices": [{"name": o.label, "lat": o.lat, "lon": o.lon, "primary": o.primary} for o in site.offices],
        "delivery": [{"name": c.name, "lat": c.lat, "lon": c.lon} for c in site.delivery_countries],
    }
    return render(request, "about.html", meta, page=page, globe_data=globe_data,
                  leaders=content.leaders.published())


@router.get("/customers", name="customers")
async def customers(request: Request):
    content = repo()
    page = content.pages.customers
    meta = PageMeta(title=page.seo.title or "Customers", description=page.seo.description,
                    path="/customers", breadcrumbs=crumbs(("Customers", "/customers")),
                    nav_key="customers")
    collab = content.news.get("ictsi-ai-yard-management")
    return render(request, "customers.html", meta, page=page, collaboration=collab)


@router.get("/partners", name="partners")
async def partners(request: Request):
    content = repo()
    page = content.pages.partners
    meta = PageMeta(title=page.seo.title or "Partners", description=page.seo.description,
                    path="/partners", breadcrumbs=crumbs(("Partners", "/partners")),
                    nav_key="partners")
    return render(request, "partners.html", meta, page=page)


@router.get("/tenders", name="tenders")
async def tenders(request: Request):
    content = repo()
    page = content.pages.tenders
    meta = PageMeta(title=page.seo.title or "Tenders", description=page.seo.description,
                    path="/tenders", breadcrumbs=crumbs(("News", "/news"), ("Tenders", "/tenders")),
                    nav_key="news")
    return render(request, "tenders.html", meta, page=page, tenders=content.tenders.published())


@router.get("/resources", name="resources")
async def resources(request: Request):
    page = repo().pages.resources
    meta = PageMeta(title=page.seo.title or "Resources", description=page.seo.description,
                    path="/resources", breadcrumbs=crumbs(("Resources", "/resources")),
                    nav_key="resources")
    return render(request, "resources/index.html", meta, page=page)


@router.get("/resources/corporate-brochure", name="brochure")
async def brochure(request: Request):
    content = repo()
    page = content.pages.resources
    doc = next(d for d in page.documents if d.slug == "corporate-brochure")
    meta = PageMeta(title=page.brochure_seo.title or "Corporate Brochure",
                    description=page.brochure_seo.description, path="/resources/corporate-brochure",
                    breadcrumbs=crumbs(("Resources", "/resources"),
                                       ("Corporate Brochure", "/resources/corporate-brochure")),
                    nav_key="resources")
    return render(request, "resources/brochure.html", meta, page=page, doc=doc,
                  products=content.products.published())


@router.get("/resources/certifications", name="certifications")
async def certifications(request: Request):
    page = repo().pages.resources
    meta = PageMeta(title=page.certifications_seo.title or "Certifications",
                    description=page.certifications_seo.description, path="/resources/certifications",
                    breadcrumbs=crumbs(("Resources", "/resources"),
                                       ("Certifications", "/resources/certifications")),
                    nav_key="resources")
    return render(request, "resources/certifications.html", meta, page=page, cert=page.certificate,
                  today=date.today())


@router.get("/privacy-policy", name="privacy")
async def privacy(request: Request):
    page = repo().pages.privacy
    meta = PageMeta(title=page.seo.title or "Privacy Policy", description=page.seo.description,
                    path="/privacy-policy", breadcrumbs=crumbs(("Privacy Policy", "/privacy-policy")))
    return render(request, "privacy.html", meta, page=page)
