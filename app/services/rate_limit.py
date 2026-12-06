"""Rate limits for the contact form and sign-in.

* ``memory``: per-process sliding window (``app.security.RateLimiter``). Fine on one server,
  where Nginx ``limit_req`` is the primary guard.
* ``database``: the same sliding window stored in the database, so every instance shares it.
  Needed on serverless hosting (Vercel), where requests are spread over short-lived
  instances that don't share memory.

Keys (visitor IP addresses) are stored only as keyed hashes, and rows are deleted once
they fall outside the window.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError

from app.config import get_settings
from app.db import session_scope, utcnow
from app.models import RateLimitHit
from app.security import RateLimiter

log = logging.getLogger("igo.rate_limit")


class DatabaseRateLimiter:
    """Sliding-window limiter shared through the database. Same interface as RateLimiter."""

    def __init__(self, bucket: str, limit: int, window_seconds: int) -> None:
        self.bucket, self.limit, self.window = bucket, limit, window_seconds
        self._secret = get_settings().secret_key.get_secret_value().encode()
        # If the database is briefly unavailable, fall back to a per-process limit
        # instead of either blocking everyone or removing the limit altogether.
        self._fallback = RateLimiter(limit, window_seconds)

    def _key(self, key: str) -> str:
        return hmac.new(self._secret, f"{self.bucket}:{key}".encode(), hashlib.sha256).hexdigest()

    def hit(self, key: str, now: datetime | None = None) -> tuple[bool, int]:
        """Record an attempt. Returns (allowed, retry_after_seconds)."""
        now = now or utcnow()
        start = now - timedelta(seconds=self.window)
        hashed = self._key(key)
        try:
            with session_scope() as db:
                db.execute(delete(RateLimitHit).where(RateLimitHit.bucket == self.bucket,
                                                      RateLimitHit.created_at <= start))
                recent = db.scalars(
                    select(RateLimitHit.created_at)
                    .where(RateLimitHit.bucket == self.bucket, RateLimitHit.key == hashed,
                           RateLimitHit.created_at > start)
                    .order_by(RateLimitHit.created_at)
                    .limit(self.limit)
                ).all()
                if len(recent) >= self.limit:
                    retry_after = self.window - (now - recent[0]).total_seconds()
                    return False, max(1, int(retry_after) + 1)
                db.add(RateLimitHit(bucket=self.bucket, key=hashed, created_at=now))
                return True, 0
        except SQLAlchemyError:
            log.warning("rate limit store unavailable; using the per-process limit", exc_info=True)
            return self._fallback.hit(key)

    def reset(self) -> None:
        self._fallback.reset()
        try:
            with session_scope() as db:
                db.execute(delete(RateLimitHit).where(RateLimitHit.bucket == self.bucket))
        except SQLAlchemyError:
            log.warning("could not clear rate limit store", exc_info=True)


def make_rate_limiter(bucket: str, limit: int, window_seconds: int) -> RateLimiter | DatabaseRateLimiter:
    if get_settings().rate_limit_backend == "database":
        return DatabaseRateLimiter(bucket, limit, window_seconds)
    return RateLimiter(limit, window_seconds)
