"""CSRF tokens, rate limiting and HTTP security headers."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import Settings

CSRF_COOKIE = "igo_csrf"
CSRF_FIELD = "csrf_token"
HONEYPOT_FIELD = "website_url"  # hidden from people; bots tend to fill it


# --------------------------------------------------------------------------- CSRF
@dataclass(frozen=True)
class TokenCheck:
    ok: bool
    reason: str = ""
    age: float = 0.0


class CsrfTokens:
    """Signed double-submit tokens.

    token = b64(nonce || issued_at) "." hex(hmac)
    The same token is set as an HttpOnly cookie and embedded in the form. A POST is
    accepted only if both match, the signature is valid and the token's age is
    within [min_age, max_age] (the minimum age doubles as a bot speed trap).
    """

    def __init__(self, secret: str) -> None:
        self._key = hashlib.sha256(("csrf:" + secret).encode()).digest()

    def _sign(self, payload: bytes) -> str:
        return hmac.new(self._key, payload, hashlib.sha256).hexdigest()[:40]

    def issue(self, now: float | None = None) -> str:
        payload = secrets.token_bytes(16) + struct.pack(">d", now if now is not None else time.time())
        return base64.urlsafe_b64encode(payload).decode().rstrip("=") + "." + self._sign(payload)

    def verify(self, form_token: str | None, cookie_token: str | None, *, min_age: float,
               max_age: float, now: float | None = None) -> TokenCheck:
        if not form_token or not cookie_token:
            return TokenCheck(False, "missing")
        if not hmac.compare_digest(form_token, cookie_token):
            return TokenCheck(False, "mismatch")
        try:
            b64, sig = form_token.split(".", 1)
            payload = base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4))
            if len(payload) != 24:
                raise ValueError
        except ValueError:
            return TokenCheck(False, "malformed")
        if not hmac.compare_digest(self._sign(payload), sig):
            return TokenCheck(False, "signature")
        age = (now if now is not None else time.time()) - struct.unpack(">d", payload[16:])[0]
        if age > max_age:
            return TokenCheck(False, "expired", age)
        if age < min_age:
            return TokenCheck(False, "too_fast", age)
        return TokenCheck(True, age=age)


# --------------------------------------------------------------------------- rate limit
class RateLimiter:
    """In-memory sliding-window limiter (per process).

    Nginx `limit_req` is the primary guard in production; this protects the app
    when it is run directly and gives a friendly message instead of a bare 503.
    """

    def __init__(self, limit: int, window_seconds: int) -> None:
        self.limit, self.window = limit, window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str, now: float | None = None) -> tuple[bool, int]:
        """Record an attempt. Returns (allowed, retry_after_seconds)."""
        now = now if now is not None else time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) >= self.limit:
                return False, int(self.window - (now - q[0])) + 1
            q.append(now)
            if len(self._hits) > 10_000:  # bound memory under abuse
                for k in [k for k, v in self._hits.items() if not v][:5_000]:
                    del self._hits[k]
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


# --------------------------------------------------------------------------- headers
BLOB_IMAGE_ORIGIN = "https://*.public.blob.vercel-storage.com"


def build_csp(settings: Settings, nonce: str) -> str:
    # Uploaded images come from Vercel Blob when MEDIA_STORAGE=blob.
    img_src = "img-src 'self' data: blob:" + (f" {BLOB_IMAGE_ORIGIN}" if settings.media_storage == "blob" else "")
    directives = [
        "default-src 'self'",
        f"script-src 'self' 'nonce-{nonce}'",
        "style-src 'self' 'unsafe-inline'",
        img_src,
        "font-src 'self'",
        "connect-src 'self'",
        "media-src 'self'",
        "worker-src 'self' blob:",
        "manifest-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self' mailto:",
        "frame-ancestors 'none'",
    ]
    if settings.is_production:
        directives.append("upgrade-insecure-requests")
    return "; ".join(directives)


def apply_security_headers(headers: MutableHeaders, settings: Settings, nonce: str, *,
                           is_static: bool = False, is_admin: bool = False) -> None:
    """Baseline headers for every response (also used for 500 pages, which bypass middleware)."""
    headers.setdefault("X-Content-Type-Options", "nosniff")
    headers.setdefault("Referrer-Policy", "same-origin" if is_admin else "strict-origin-when-cross-origin")
    headers.setdefault("X-Frame-Options", "DENY")
    headers.setdefault("Permissions-Policy",
                       "camera=(), microphone=(), geolocation=(), payment=(), usb=(), browsing-topics=()")
    headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    if not is_static:
        headers.setdefault("Content-Security-Policy", build_csp(settings, nonce))
    if settings.hsts_enabled:
        headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    if not settings.indexable or is_admin:
        headers.setdefault("X-Robots-Tag", "noindex, nofollow")
    if is_admin:
        # no-transform: intermediaries (Cloudflare, nginx) must not compress admin pages,
        # which contain secret tokens next to reflected input (BREACH mitigation).
        headers["Cache-Control"] = "no-store, no-transform"


# --------------------------------------------------------------------------- request size
class RequestTooLarge(Exception):
    pass


class BodySizeLimitMiddleware:
    """Rejects oversized request bodies with 413 before the application parses them.

    Defence in depth: nginx also limits body size in production. Limits:
    * news and leadership create/update (one image upload): `upload_limit`
    * other /admin forms: `admin_limit`
    * everything else (contact form, sign-in): `default_limit`
    """

    def __init__(self, app: ASGIApp, default_limit: int = 64 * 1024, admin_limit: int = 256 * 1024,
                 upload_limit: int = 10 * 1024 * 1024) -> None:
        import re
        self.app = app
        self.default_limit, self.admin_limit, self.upload_limit = default_limit, admin_limit, upload_limit
        self._upload_paths = re.compile(r"^/admin/(news|leadership)/(new|\d+)$")

    def _limit(self, path: str) -> int:
        if self._upload_paths.match(path):
            return self.upload_limit
        return self.admin_limit if path.startswith("/admin") else self.default_limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            await self.app(scope, receive, send)
            return
        limit = self._limit(scope["path"])
        for name, value in scope.get("headers", []):
            if name == b"content-length":
                try:
                    if int(value) > limit:
                        await self._reject(send)
                        return
                except ValueError:
                    await self._reject(send, 400, b"Invalid Content-Length")
                    return
        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise RequestTooLarge()
            return message

        started = False

        async def tracking_send(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except RequestTooLarge:
            if not started:
                await self._reject(send)

    @staticmethod
    async def _reject(send: Send, status: int = 413, body: bytes = b"Request body too large") -> None:
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"text/plain; charset=utf-8"),
                                (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})


# --------------------------------------------------------------------------- compression
class SelectiveGZipMiddleware:
    """GZip for public pages only; never for /admin (BREACH mitigation)."""

    def __init__(self, app: ASGIApp, minimum_size: int = 1024) -> None:
        from starlette.middleware.gzip import GZipMiddleware
        self.app = app
        self.gzip = GZipMiddleware(app, minimum_size=minimum_size)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"].startswith("/admin"):
            await self.app(scope, receive, send)
        else:
            await self.gzip(scope, receive, send)


class SecurityHeadersMiddleware:
    """Adds a per-request CSP nonce and security headers to every response."""

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        nonce = secrets.token_urlsafe(16)
        scope.setdefault("state", {})["csp_nonce"] = nonce
        is_static = scope["path"].startswith(("/static/", "/media/"))
        is_admin = scope["path"].startswith("/admin")

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                apply_security_headers(MutableHeaders(scope=message), self.settings, nonce,
                                       is_static=is_static, is_admin=is_admin)
            await send(message)

        await self.app(scope, receive, send_wrapper)
