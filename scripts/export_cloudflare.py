"""Render the public website and committed starter content for Workers Static Assets."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import os
import re
import shutil
import tempfile
from pathlib import Path
from urllib.parse import quote

import httpx2


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_DIR = ROOT / "var" / "cloudflare-static"
BOOTSTRAP = re.compile(r'<script nonce="[^"]+">(.*?)</script>', re.DOTALL)
SYSTEM_FILES = ("/sitemap.xml", "/robots.txt", "/site.webmanifest", "/.well-known/security.txt")
SECURITY_HEADERS = (
    "content-security-policy", "x-content-type-options", "x-frame-options", "referrer-policy",
    "permissions-policy", "cross-origin-opener-policy",
)


async def render_site(output: Path, database: Path) -> None:
    os.environ.update({
        "ENVIRONMENT": "test", "DEBUG": "false", "AUTO_MIGRATE": "true",
        "DATABASE_URL": f"sqlite:///{database}", "VERCEL": "false",
        "MEDIA_STORAGE": "local", "MEDIA_DIR": str(database.parent / "media"),
        "EMAIL_BACKEND": "disabled", "SITE_URL": "https://igosolutions.eu",
        "SHOW_CONTENT_PLACEHOLDERS": "false", "ALLOWED_HOSTS": '["igosolutions.eu"]',
    })
    # Initialize the build's private SQLite database before using production SEO metadata.
    os.environ.pop("DATABASE_URL_UNPOOLED", None)
    from app.config import Settings, get_settings

    Settings.model_config["env_file"] = None
    from app.dependencies import repo
    from app.main import app
    from app.redirects import build_redirect_map
    from app.routers.system import sitemap_paths
    from app.templating import STATIC_DIR, env

    settings = get_settings()
    settings.environment = "production"
    env.globals["static_export"] = True
    content = repo()
    if content.report.errors or not all(
        collection.published() for collection in (content.jobs, content.news, content.leaders)
    ):
        raise RuntimeError("Starter content could not be loaded from the export database")

    shutil.copytree(STATIC_DIR, output / "static", ignore=shutil.ignore_patterns(".*"))
    shutil.copyfile(STATIC_DIR / "images/branding/favicon.ico", output / "favicon.ico")
    routes = [path for path, _ in sitemap_paths()]
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport, base_url=settings.site_url) as client:
        header_rules = None
        for route in (*routes, *SYSTEM_FILES, "/404.html"):
            relative = route.lstrip("/")
            if route == "/404.html":
                response = await client.get("/static-export-404")
                expected_status = 404
            else:
                response = await client.get(route)
                expected_status = 200
            if response.status_code != expected_status:
                raise RuntimeError(f"Export of {route} returned HTTP {response.status_code}")
            if route in SYSTEM_FILES:
                path = output / relative
                content_bytes = response.content
            else:
                path = output / (relative if route == "/404.html" else f"{relative or 'index'}.html")
                bootstrap = BOOTSTRAP.search(response.text)
                if not bootstrap:
                    raise RuntimeError(f"Missing CSP bootstrap script on {route}")
                script_hash = base64.b64encode(hashlib.sha256(bootstrap[1].encode()).digest()).decode()
                headers = {header: response.headers[header] for header in SECURITY_HEADERS}
                headers["content-security-policy"] = re.sub(
                    r"'nonce-[^']+'", f"'sha256-{script_hash}'", headers["content-security-policy"]
                )
                if header_rules is None:
                    header_rules = headers
                elif headers != header_rules:
                    raise RuntimeError(f"Unexpected security header difference on {route}")
                content_bytes = BOOTSTRAP.sub(r"<script>\1</script>", response.text).encode("utf-8")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content_bytes)

    redirects = {}
    for old, new in build_redirect_map(content).items():
        redirects[quote(old, safe="/")] = new
        redirects.setdefault(quote(old.lower(), safe="/"), new)
    (output / "_redirects").write_text(
        "".join(f"{old} {new} 301\n" for old, new in redirects.items()), encoding="utf-8"
    )
    (output / "_headers").write_text(
        "/*\n" + "".join(f"  {key}: {value}\n" for key, value in header_rules.items()), encoding="utf-8"
    )
    print(f"Exported {len(routes)} pages to {PUBLIC_DIR.relative_to(ROOT)}.")


def main() -> None:
    PUBLIC_DIR.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cloudflare-export-", dir=PUBLIC_DIR.parent) as work:
        work_dir = Path(work)
        output = work_dir / "site"
        output.mkdir()
        asyncio.run(render_site(output, work_dir / "build.sqlite"))
        if PUBLIC_DIR.exists():
            shutil.rmtree(PUBLIC_DIR)
        output.rename(PUBLIC_DIR)


if __name__ == "__main__":
    main()
