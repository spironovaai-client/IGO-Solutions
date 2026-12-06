"""Content loading, validation resilience, and migration coverage."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from app.config import APP_DIR, PROJECT_DIR
from app.services.content_loader import CONTENT_DIR, ContentError, ContentRepository, get_repository

SOURCE_README = PROJECT_DIR.parent / "README.txt"


@pytest.fixture
def content_copy(tmp_path) -> Path:
    dest = tmp_path / "content"
    shutil.copytree(CONTENT_DIR, dest)
    return dest


def test_bundled_content_is_valid():
    repo = get_repository()
    assert repo.report.errors == []
    assert repo.report.warnings == []
    assert len(repo.services.published()) == 5
    assert len(repo.products.published()) >= 7
    assert len(repo.jobs.published()) == 4


def test_invalid_item_is_skipped_not_fatal(content_copy):
    products = json.loads((content_copy / "products.json").read_text())
    products[0]["slug"] = "Not A Valid Slug!"
    products[1].pop("seo")
    (content_copy / "products.json").write_text(json.dumps(products))
    repo = ContentRepository(content_copy)
    assert len(repo.report.errors) == 2
    assert len(repo.products.items) == len(products) - 2
    assert repo.products.get("i-bpm") is not None


def test_duplicate_slug_skipped(content_copy):
    services = json.loads((content_copy / "services.json").read_text())
    services.append(services[0])
    (content_copy / "services.json").write_text(json.dumps(services))
    repo = ContentRepository(content_copy)
    assert any("duplicate slug" in e for e in repo.report.errors)
    assert len(repo.services.items) == 5


def test_dangling_references_are_pruned(content_copy):
    services = json.loads((content_copy / "services.json").read_text())
    services[0]["related_products"].append("ghost-product")
    (content_copy / "services.json").write_text(json.dumps(services))
    repo = ContentRepository(content_copy)
    assert "ghost-product" not in repo.services.items[0].related_products
    assert any("ghost-product" in w for w in repo.report.warnings)


def test_unpublished_items_are_hidden(content_copy):
    products = json.loads((content_copy / "products.json").read_text())
    for p in products:
        if p["slug"] == "rtls":
            p["published"] = False
    (content_copy / "products.json").write_text(json.dumps(products))
    repo = ContentRepository(content_copy)
    assert repo.products.get("rtls") is None
    assert all(p.slug != "rtls" for p in repo.products.published())


def test_broken_json_raises_content_error(content_copy):
    (content_copy / "tenders.json").write_text("{not json")
    with pytest.raises(ContentError):
        ContentRepository(content_copy)


def test_auto_reload_keeps_last_good_content(content_copy):
    repo = ContentRepository(content_copy, auto_reload=True)
    version = repo.version
    (content_copy / "pages.json").write_text("{broken")
    repo.refresh_if_changed()
    assert repo.version == version and repo.pages.site.name == "IGO Solutions"


def test_seo_descriptions_have_sensible_length():
    repo = get_repository()
    for coll in (repo.services, repo.products, repo.jobs, repo.news):
        for item in coll.items:
            assert 50 <= len(item.seo.description) <= 170, item.slug


@pytest.mark.skipif(not SOURCE_README.exists(), reason="source content package not alongside project")
def test_every_legacy_url_from_source_package_redirects(client):
    """Each page in the supplied content package's index must 301 to its new home."""
    from urllib.parse import unquote, urlparse

    lines = [l for l in SOURCE_README.read_text().splitlines() if "|" in l and "igosolutions.eu" in l]
    assert len(lines) == 28
    for line in lines:
        _, url = [p.strip() for p in line.split("|", 1)]
        path = unquote(urlparse(url).path)
        if path == "/":
            continue
        resp = client.get(path)
        assert resp.status_code == 301, f"{path} has no redirect"
        target = resp.headers["location"]
        assert target != "/", f"{path} must not redirect to the homepage"
        follow = client.get(target)
        assert follow.status_code == 200, f"{path} -> {target} is broken"


def test_legacy_redirect_is_case_insensitive(client):
    resp = client.get("/java.html")
    assert resp.status_code == 301 and resp.headers["location"] == "/careers/java-developer"


def test_trailing_slash_redirect(client):
    resp = client.get("/products/")
    assert resp.status_code == 301 and resp.headers["location"] == "/products"


@pytest.mark.parametrize("path", ["//evil.example/", "///evil.example/", "/\\evil.example/"])
def test_trailing_slash_redirect_is_not_an_open_redirect(client, path):
    resp = client.get(path)
    if resp.status_code == 301:
        location = resp.headers["location"]
        assert location.startswith("/") and not location.startswith("//")
        assert "\\" not in location


def test_unknown_legacy_url_is_404_not_homepage(client):
    assert client.get("/some-old-page.html").status_code == 404


def test_vendor_files_match_lock():
    lock = json.loads((PROJECT_DIR / "vendor.lock.json").read_text())
    import hashlib
    for entry in lock["files"]:
        data = (APP_DIR / "static" / "vendor" / entry["path"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == entry["sha256"], entry["path"]
