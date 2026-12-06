"""301 redirects from the legacy igosolutions.eu URLs, plus trailing-slash cleanup.

The map is built from two sources:
* PAGE_REDIRECTS below for one-off pages;
* `legacy_urls` on every content record (services, products, jobs, news, tenders),
  so moving or adding content keeps its redirect next to the content itself.

Matching is on the decoded path ("/Business%20Consulting.html" arrives as
"/Business Consulting.html"), exact first, then case-insensitive. Unknown old
URLs are NOT sent to the homepage; they get a helpful 404 instead.

Security: an old address may never shadow a real page. Paths that belong to the
application (the homepage, /admin, /static, /media, /contact, every fixed route such
as /about or /sitemap.xml, and every live content page) are rejected when editors
enter them and are filtered out again when the map is built. Matching is
case-insensitive, so the check is too.
"""

from __future__ import annotations

from urllib.parse import quote

from starlette.types import ASGIApp, Receive, Scope, Send

PAGE_REDIRECTS: dict[str, str] = {
    "/index.html": "/",
    "/home.html": "/",
    "/about.html": "/about",
    "/customer.html": "/customers",
    "/partner.html": "/partners",
    "/contact.html": "/contact",
    "/career.html": "/careers",
    "/news.html": "/news",
    "/tenders.html": "/tenders",
    "/img/IGO Corporate Brochure.pdf": "/static/documents/igo-corporate-brochure.pdf",
    "/pdf/IGO Solutions Private Limited.pdf": "/resources/certifications",
}


# Prefixes that must never be redirected (compared case-insensitively).
RESERVED_PREFIXES = ("/admin", "/static", "/media", "/contact")
_APP_PATHS: set[str] = set()   # fixed (parameter-free) application routes, registered at start-up


def register_app_paths(paths) -> None:
    _APP_PATHS.update(p.lower() for p in paths)


def protected_path_reason(path: str, live_paths: set[str] | frozenset = frozenset()) -> str | None:
    """Why `path` may not be used as an old (redirecting) address, or None if it may."""
    p = (path.rstrip("/") or "/").lower()
    if p == "/":
        return "the homepage"
    for prefix in RESERVED_PREFIXES:
        if p == prefix or p.startswith(prefix + "/"):
            return f"a protected area of the site ({prefix})"
    if p in _APP_PATHS:
        return "an existing page"
    if p in {lp.lower() for lp in live_paths}:
        return "a live page"
    return None


def build_redirect_map(repo) -> dict[str, str]:
    mapping = dict(PAGE_REDIRECTS)
    collections = (
        ("/services", repo.services),
        ("/products", repo.products),
        ("/careers", repo.jobs),
        ("/news", repo.news),
        ("/leadership", repo.leaders),
    )
    # A redirect must never shadow a real page (homepage, admin, fixed routes, live content).
    live = {f"{prefix}/{item.slug}" for prefix, coll in collections for item in coll.published()}
    for prefix, coll in collections:
        for item in coll.published():
            for old in item.legacy_urls:
                mapping.setdefault(old, f"{prefix}/{item.slug}")
    for tender in repo.tenders.published():
        for old in tender.legacy_urls:
            mapping.setdefault(old, "/tenders")
    return {old: new for old, new in mapping.items() if protected_path_reason(old, live) is None}


class RedirectTable:
    """Exact + case-insensitive lookup, rebuilt only when the content version changes."""

    def __init__(self, get_repo) -> None:
        self.get_repo = get_repo
        self._version = -1
        self.exact: dict[str, str] = {}
        self.lower: dict[str, str] = {}

    def lookup(self, path: str) -> str | None:
        repo = self.get_repo()
        if repo.version != self._version:
            self.exact = build_redirect_map(repo)
            self.lower = {k.lower(): v for k, v in self.exact.items()}
            self._version = repo.version
        return self.exact.get(path) or self.lower.get(path.lower())


class LegacyRedirectMiddleware:
    def __init__(self, app: ASGIApp, table: RedirectTable) -> None:
        self.app = app
        self.table = table

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] not in ("GET", "HEAD"):
            await self.app(scope, receive, send)
            return
        path: str = scope["path"]
        target = None
        lowered = path.lower()
        if not lowered.startswith(("/static/", "/media/")):
            # Protected areas are never looked up in the redirect map (defence in depth).
            if not any(lowered == p or lowered.startswith(p + "/") for p in RESERVED_PREFIXES):
                target = self.table.lookup(path)
            if target is None and len(path) > 1 and path.endswith("/"):
                # Collapse leading slashes too: "//evil.example/" must never become a
                # protocol-relative Location ("//evil.example") – that would be an open redirect.
                target = "/" + path.strip("/")
                qs = scope.get("query_string", b"").decode("latin-1")
                if qs:
                    target += "?" + qs
        if target is None:
            await self.app(scope, receive, send)
            return
        await send({
            "type": "http.response.start",
            "status": 301,
            "headers": [
                (b"location", quote(target, safe="/?=&#%").encode("latin-1")),
                (b"cache-control", b"public, max-age=86400"),
                (b"content-length", b"0"),
            ],
        })
        await send({"type": "http.response.body", "body": b""})
