"""Admin authentication, sessions, CSRF and role permissions.

* Passwords: Argon2id (argon2-cffi), transparently re-hashed when parameters change.
* Sessions: random 256-bit token in an HttpOnly, SameSite=Strict cookie scoped to /admin;
  only its SHA-256 is stored, so a database leak does not expose live sessions.
  Idle timeout and absolute lifetime are enforced server-side; sessions can be revoked.
* CSRF: every admin form carries the session's synchroniser token.
* Lockout: an account is locked for a while after repeated failed logins, and login
  attempts are also rate-limited per IP.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import timedelta
from functools import lru_cache

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Depends, Request
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from starlette.datastructures import FormData

from app.config import get_settings
from app.db import get_db, utcnow
from app.models import AdminSession, User
from app.security import RateLimiter
from app.services.rate_limit import DatabaseRateLimiter, make_rate_limiter

SESSION_COOKIE = "igo_admin"
LOGIN_CSRF_COOKIE = "igo_admin_login"

PERMISSIONS: dict[str, set[str]] = {
    "admin": {"dashboard", "news", "careers", "leadership", "users", "activity"},
    "hr": {"dashboard", "careers", "leadership"},
}

_hasher = PasswordHasher()
_DUMMY_HASH = _hasher.hash("timing-equaliser-not-a-real-password")
COMMON_PASSWORDS = {"password1234", "123456789012", "qwertyuiop12", "igosolutions1", "changeme1234",
                    "admin1234567", "welcome12345", "password12345"}


class AdminLoginRequired(Exception):
    def __init__(self, next_path: str = "/admin") -> None:
        self.next_path = next_path


class AdminForbidden(Exception):
    pass


class AdminCsrfError(Exception):
    pass


# --------------------------------------------------------------------------- passwords
def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    try:
        return _hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


def password_problems(password: str, email: str = "") -> list[str]:
    problems = []
    if len(password) < 12:
        problems.append("Use at least 12 characters.")
    if len(password) > 128:
        problems.append("Use no more than 128 characters.")
    local = email.split("@")[0].lower()
    if local and len(local) >= 3 and local in password.lower():
        problems.append("Don't include your email name in the password.")
    if password.lower() in COMMON_PASSWORDS or len(set(password)) < 5:
        problems.append("This password is too easy to guess.")
    return problems


# --------------------------------------------------------------------------- permissions
def can(user: User | None, permission: str) -> bool:
    return bool(user and user.is_active and permission in PERMISSIONS.get(user.role, set()))


@dataclass
class AdminContext:
    user: User
    session: AdminSession

    @property
    def csrf_token(self) -> str:
        return self.session.csrf_token

    def can(self, permission: str) -> bool:
        return can(self.user, permission)


# --------------------------------------------------------------------------- sessions
def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, user: User, ip: str, user_agent: str) -> str:
    s = get_settings()
    now = utcnow()
    token = secrets.token_urlsafe(32)
    db.execute(delete(AdminSession).where(AdminSession.expires_at < now))  # housekeeping
    db.add(AdminSession(
        id=_hash_token(token), user_id=user.id, csrf_token=secrets.token_urlsafe(32),
        created_at=now, last_seen_at=now, expires_at=now + timedelta(hours=s.admin_session_max_hours),
        ip=ip[:64], user_agent=user_agent[:255],
    ))
    return token


def load_session(db: Session, token: str | None) -> AdminSession | None:
    if not token or len(token) > 100:
        return None
    sess = db.get(AdminSession, _hash_token(token))
    if sess is None:
        return None
    s = get_settings()
    now = utcnow()
    idle_limit = sess.last_seen_at + timedelta(minutes=s.admin_session_idle_minutes)
    if sess.expires_at <= now or idle_limit <= now or not sess.user.is_active:
        db.delete(sess)
        db.commit()
        return None
    if (now - sess.last_seen_at).total_seconds() > 60:
        sess.last_seen_at = now
        db.commit()
    return sess


def destroy_session(db: Session, token: str | None) -> None:
    if token:
        db.execute(delete(AdminSession).where(AdminSession.id == _hash_token(token)))


def revoke_user_sessions(db: Session, user_id: int, keep_session_id: str | None = None) -> None:
    stmt = delete(AdminSession).where(AdminSession.user_id == user_id)
    if keep_session_id:
        stmt = stmt.where(AdminSession.id != keep_session_id)
    db.execute(stmt)


def set_session_cookie(response, token: str) -> None:
    s = get_settings()
    response.set_cookie(SESSION_COOKIE, token, max_age=s.admin_session_max_hours * 3600, path="/admin",
                        httponly=True, secure=s.is_production, samesite="strict")


def clear_session_cookie(response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/admin")


# --------------------------------------------------------------------------- login
@lru_cache
def login_rate_limiter() -> RateLimiter | DatabaseRateLimiter:
    return make_rate_limiter("login", limit=10, window_seconds=600)


@dataclass
class LoginResult:
    user: User | None
    error: str | None


def authenticate(db: Session, email: str, password: str) -> LoginResult:
    s = get_settings()
    now = utcnow()
    generic = "The email address or password is incorrect."
    user = db.scalar(select(User).where(func.lower(User.email) == email.strip().lower()))
    if user is None or not user.is_active:
        verify_password(_DUMMY_HASH, password)  # equalise timing
        return LoginResult(None, generic)
    if user.locked_until and user.locked_until > now:
        minutes = max(1, int((user.locked_until - now).total_seconds() // 60) + 1)
        return LoginResult(None, f"Too many failed attempts. Please wait {minutes} minute"
                                 f"{'s' if minutes != 1 else ''} and try again.")
    if not verify_password(user.password_hash, password):
        user.failed_logins += 1
        if user.failed_logins >= s.admin_max_failed_logins:
            user.locked_until = now + timedelta(minutes=s.admin_lockout_minutes)
            user.failed_logins = 0
        return LoginResult(None, generic)
    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = now
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    return LoginResult(user, None)


# --------------------------------------------------------------------------- dependencies
def current_admin(request: Request, db: Session = Depends(get_db)) -> AdminContext:
    sess = load_session(db, request.cookies.get(SESSION_COOKIE))
    if sess is None:
        raise AdminLoginRequired(request.url.path)
    ctx = AdminContext(sess.user, sess)
    request.state.admin = ctx
    return ctx


def require(permission: str):
    def dependency(ctx: AdminContext = Depends(current_admin)) -> AdminContext:
        if not ctx.can(permission):
            raise AdminForbidden()
        return ctx

    return dependency


async def admin_form(request: Request) -> FormData:
    """Admin form without file uploads (any file part is rejected with 400)."""
    return await request.form(max_files=0, max_fields=100)


async def admin_upload_form(request: Request) -> FormData:
    """Admin form that may carry one image (news cover, leadership portrait)."""
    return await request.form(max_files=1, max_fields=100)


def check_csrf(form: FormData, ctx: AdminContext) -> None:
    token = form.get("csrf_token")
    if not isinstance(token, str) or not hmac.compare_digest(token, ctx.csrf_token):
        raise AdminCsrfError()


def safe_next(path: str | None) -> str:
    """Only allow redirects back into the admin area (no open redirects)."""
    if path and path.startswith("/admin") and not path.startswith("//") and "\\" not in path \
            and not path.startswith("/admin/login"):
        return path
    return "/admin"
