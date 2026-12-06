"""Route, SEO and security-header tests."""

from __future__ import annotations

import json
import re
from xml.etree import ElementTree

import pytest

from app.services.content_loader import get_repository

STATIC_PAGES = [
    "/", "/about", "/customers", "/partners", "/contact", "/services", "/products", "/careers",
    "/news", "/tenders", "/resources", "/resources/corporate-brochure", "/resources/certifications",
    "/privacy-policy", "/leadership", "/contact/thank-you",
]


def all_content_paths() -> list[str]:
    repo = get_repository()
    return (
        [f"/services/{s.slug}" for s in repo.services.published()]
        + [f"/products/{p.slug}" for p in repo.products.published()]
        + [f"/careers/{j.slug}" for j in repo.jobs.published()]
        + [f"/news/{a.slug}" for a in repo.news.published()]
        + [f"/leadership/{p.slug}" for p in repo.leaders.published()]
    )


@pytest.mark.parametrize("path", STATIC_PAGES + all_content_paths())
def test_page_renders(client, path):
    resp = client.get(path)
    assert resp.status_code == 200, path
    assert resp.headers["content-type"].startswith("text/html")
    html = resp.text
    assert html.count("<h1") == 1, f"{path} must have exactly one <h1>"
    assert re.search(r"<title>[^<]{10,}</title>", html)
    assert 'name="description"' in html
    assert 'rel="canonical" href="https://igosolutions.eu' in html
    assert 'property="og:title"' in html
    assert 'id="main"' in html and "Skip to main content" in html


def test_titles_and_descriptions_are_unique(client):
    titles, descriptions = {}, {}
    for path in STATIC_PAGES[:-1] + all_content_paths():
        html = client.get(path).text
        title = re.search(r"<title>(.*?)</title>", html).group(1)
        desc = re.search(r'name="description" content="(.*?)"', html).group(1)
        assert title not in titles, f"duplicate title on {path} and {titles.get(title)}"
        assert desc not in descriptions, f"duplicate description on {path} and {descriptions.get(desc)}"
        titles[title], descriptions[desc] = path, path


@pytest.mark.parametrize("path", ["/does-not-exist", "/services/unknown", "/products/unknown",
                                  "/careers/unknown", "/news/unknown"])
def test_unknown_pages_return_branded_404(client, path):
    resp = client.get(path)
    assert resp.status_code == 404
    assert "We couldn't find that page" in resp.text


def test_invalid_slug_characters_404(client):
    assert client.get("/products/..%2F..%2Fetc").status_code == 404


def test_structured_data_is_valid_json(client):
    html = client.get("/products/i-know").text
    blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
    types = [json.loads(b)["@type"] for b in blocks]
    assert "SoftwareApplication" in types and "BreadcrumbList" in types
    home = client.get("/").text
    home_types = [json.loads(b)["@type"] for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', home, re.S)]
    assert {"Organization", "WebSite"} <= set(home_types)


def test_sitemap_lists_every_page(client):
    resp = client.get("/sitemap.xml")
    assert resp.status_code == 200
    root = ElementTree.fromstring(resp.content)
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    locs = {el.text for el in root.findall("s:url/s:loc", ns)}
    for path in STATIC_PAGES[:-1] + all_content_paths():
        assert f"https://igosolutions.eu{path}" in locs, path
    assert "https://igosolutions.eu/contact/thank-you" not in locs


def test_robots_blocks_indexing_outside_production(client):
    body = client.get("/robots.txt").text
    assert "Disallow: /" in body


def test_security_headers(client):
    resp = client.get("/")
    h = resp.headers
    csp = h["content-security-policy"]
    assert "default-src 'self'" in csp and "frame-ancestors 'none'" in csp
    assert "script-src 'self' 'nonce-" in csp and "unsafe-eval" not in csp
    nonce = re.search(r"'nonce-([^']+)'", csp).group(1)
    assert f'nonce="{nonce}"' in resp.text, "inline script must carry the per-request nonce"
    assert h["x-content-type-options"] == "nosniff"
    assert h["x-frame-options"] == "DENY"
    assert h["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "x-robots-tag" in h  # non-production


def test_nonce_changes_per_request(client):
    a = client.get("/").headers["content-security-policy"]
    b = client.get("/").headers["content-security-policy"]
    assert a != b


def test_static_assets_are_versioned_and_cached(client):
    html = client.get("/").text
    css = re.search(r'href="(/static/css/style\.css\?v=[0-9a-f]{10})"', html)
    assert css, "stylesheet should be cache-busted"
    resp = client.get(css.group(1))
    assert resp.status_code == 200
    assert "immutable" in resp.headers["cache-control"]


def test_health(client):
    resp = client.get("/healthz")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok" and data["content"]["errors"] == 0
    assert client.head("/healthz").status_code == 200


def test_no_debug_or_docs_endpoints(client):
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404


def test_gzip_compression(client):
    resp = client.get("/", headers={"Accept-Encoding": "gzip"})
    assert resp.headers.get("content-encoding") == "gzip"


def test_product_demo_links_prefill_contact_form(client):
    html = client.get("/products/i-cats").text
    assert "/contact?subject=demo&amp;interest=product:i-cats" in html
    form = client.get("/contact?subject=demo&interest=product:i-cats").text
    assert re.search(r'<option value="demo"\s+selected', form)
    assert re.search(r'<option value="product:i-cats"\s+selected', form)
