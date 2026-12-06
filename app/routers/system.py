"""sitemap.xml, robots.txt, web manifest and health check."""

from __future__ import annotations

from xml.sax.saxutils import escape

from fastapi import APIRouter
from fastapi.responses import JSONResponse, PlainTextResponse, Response

from app.config import get_settings
from app.dependencies import repo
from app.seo import absolute
from app.templating import static_url

router = APIRouter()

STATIC_PAGES = [
    ("/", "1.0"), ("/about", "0.8"), ("/services", "0.9"), ("/products", "0.9"),
    ("/leadership", "0.6"), ("/customers", "0.6"), ("/partners", "0.6"), ("/careers", "0.7"), ("/news", "0.6"),
    ("/tenders", "0.5"), ("/resources", "0.5"), ("/resources/corporate-brochure", "0.5"),
    ("/resources/certifications", "0.5"), ("/contact", "0.8"), ("/privacy-policy", "0.2"),
]


def sitemap_paths() -> list[tuple[str, str]]:
    content = repo()
    paths = list(STATIC_PAGES)
    paths += [(f"/services/{s.slug}", "0.8") for s in content.services.published()]
    paths += [(f"/products/{p.slug}", "0.8") for p in content.products.published()]
    paths += [(f"/careers/{j.slug}", "0.5") for j in content.jobs.published()]
    paths += [(f"/news/{a.slug}", "0.5") for a in content.news.published()]
    paths += [(f"/leadership/{p.slug}", "0.4") for p in content.leaders.published()]
    return paths


@router.get("/sitemap.xml", include_in_schema=False)
async def sitemap() -> Response:
    urls = "".join(
        f"<url><loc>{escape(absolute(path))}</loc><priority>{prio}</priority></url>"
        for path, prio in sitemap_paths()
    )
    xml = ('<?xml version="1.0" encoding="UTF-8"?>'
           f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>')
    return Response(xml, media_type="application/xml")


@router.get("/robots.txt", include_in_schema=False)
async def robots() -> PlainTextResponse:
    if get_settings().indexable:
        body = f"User-agent: *\nAllow: /\nDisallow: /contact/thank-you\nDisallow: /admin\n\nSitemap: {absolute('/sitemap.xml')}\n"
    else:  # staging / development must never be indexed
        body = "User-agent: *\nDisallow: /\n"
    return PlainTextResponse(body)


@router.get("/site.webmanifest", include_in_schema=False)
async def manifest() -> JSONResponse:
    return JSONResponse({
        "name": "IGO Solutions",
        "short_name": "IGO",
        "start_url": "/",
        "display": "browser",
        "background_color": "#ffffff",
        "theme_color": "#0A1F3F",
        "icons": [
            {"src": static_url("images/branding/igo-emblem-192.png"), "sizes": "192x192", "type": "image/png"},
            {"src": static_url("images/branding/igo-emblem-512.png"), "sizes": "512x512", "type": "image/png"},
            {"src": static_url("images/branding/icon-maskable-512.png"), "sizes": "512x512",
             "type": "image/png", "purpose": "maskable"},
        ],
    }, media_type="application/manifest+json")


@router.api_route("/healthz", methods=["GET", "HEAD"], include_in_schema=False)
def health() -> JSONResponse:
    """Liveness + database check. Detailed counts only outside production (no information leak)."""
    from sqlalchemy import text

    from app import db as database
    db_ok = True
    try:
        with database.SessionLocal() as session:
            session.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        db_ok = False
    body: dict = {"status": "ok" if db_ok else "degraded", "database": "ok" if db_ok else "unavailable"}
    if not get_settings().is_production:
        content = repo()
        body["content"] = {
            "services": len(content.services.published()),
            "products": len(content.products.published()),
            "jobs": len(content.jobs.published()),
            "news": len(content.news.published()),
            "leaders": len(content.leaders.published()),
            "errors": len(content.report.errors),
        }
    return JSONResponse(body, status_code=200 if db_ok else 503, headers={"Cache-Control": "no-store"})


@router.get("/.well-known/security.txt", include_in_schema=False)
async def security_txt() -> PlainTextResponse:
    """RFC 9116: how to report a vulnerability."""
    import datetime as dt
    site = repo().pages.site
    expires = (dt.datetime.now(dt.UTC) + dt.timedelta(days=180)).replace(microsecond=0)
    return PlainTextResponse(
        f"Contact: mailto:{site.email}\n"
        f"Expires: {expires.isoformat().replace('+00:00', 'Z')}\n"
        "Preferred-Languages: en\n"
        f"Canonical: {absolute('/.well-known/security.txt')}\n"
    )
