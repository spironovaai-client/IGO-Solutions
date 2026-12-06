"""Sign in / sign out, own account, user management and the activity log."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.admin.auth import (
    LOGIN_CSRF_COOKIE, SESSION_COOKIE, AdminContext, admin_form, authenticate, check_csrf,
    clear_session_cookie, create_session, destroy_session, hash_password, load_session, login_rate_limiter,
    password_problems, require, revoke_user_sessions, safe_next, set_session_cookie, verify_password,
)
from app.admin.common import admin_render, audit, redirect
from app.admin.forms import text
from app.config import get_settings
from app.db import get_db, utcnow
from app.dependencies import client_ip, csrf
from app.models import ROLES, AuditLog, User

router = APIRouter(prefix="/admin")
_email = TypeAdapter(EmailStr)


# --------------------------------------------------------------------------- login
def _login_page(request: Request, *, error: str | None = None, email: str = "", next_path: str = "/admin",
                status: int = 200):
    token = csrf().issue()
    resp = admin_render(request, "login.html", None, title="Sign in", error=error, email=email,
                        next_path=next_path, csrf_token=token, status_code=status)
    resp.set_cookie(LOGIN_CSRF_COOKIE, token, max_age=3600, path="/admin", httponly=True,
                    secure=get_settings().is_production, samesite="strict")
    return resp


@router.get("/login", name="admin_login")
def login_page(request: Request, next: str = "/admin", db: Session = Depends(get_db)):
    if load_session(db, request.cookies.get(SESSION_COOKIE)):
        return redirect(safe_next(next))
    return _login_page(request, next_path=safe_next(next))


@router.post("/login")
def login_submit(request: Request, form=Depends(admin_form), db: Session = Depends(get_db)):
    email = text(form, "email")[:254]
    password = form.get("password") if isinstance(form.get("password"), str) else ""
    next_path = safe_next(text(form, "next"))
    allowed, _ = login_rate_limiter().hit(client_ip(request))
    if not allowed:
        return _login_page(request, error="Too many sign-in attempts from this network. Please wait a few minutes.",
                           email=email, next_path=next_path, status=429)
    check = csrf().verify(text(form, "csrf_token"), request.cookies.get(LOGIN_CSRF_COOKIE), min_age=0,
                          max_age=3600)
    if not check.ok:
        return _login_page(request, error="Your sign-in page expired. Please try again.", email=email,
                           next_path=next_path, status=400)
    result = authenticate(db, email, password)
    if result.user is None:
        audit(db, request, None, "login_failed", f"Failed sign-in for {email[:80]}", email=email)
        db.commit()
        return _login_page(request, error=result.error, email=email, next_path=next_path, status=400)
    destroy_session(db, request.cookies.get(SESSION_COOKIE))  # never keep a pre-login session alive
    token = create_session(db, result.user, client_ip(request), request.headers.get("user-agent", ""))
    ctx = AdminContext(result.user, None)  # type: ignore[arg-type]
    audit(db, request, ctx, "login", "Signed in")
    db.commit()
    resp = redirect(next_path)
    set_session_cookie(resp, token)
    resp.delete_cookie(LOGIN_CSRF_COOKIE, path="/admin")
    return resp


@router.post("/logout", name="admin_logout")
def logout(request: Request, ctx: AdminContext = Depends(require("dashboard")), form=Depends(admin_form),
           db: Session = Depends(get_db)):
    check_csrf(form, ctx)
    audit(db, request, ctx, "logout", "Signed out")
    destroy_session(db, request.cookies.get(SESSION_COOKIE))
    db.commit()
    resp = redirect("/admin/login", "You have been signed out.")
    clear_session_cookie(resp)
    return resp


# --------------------------------------------------------------------------- own account
@router.get("/account", name="admin_account")
def account(request: Request, ctx: AdminContext = Depends(require("dashboard"))):
    return admin_render(request, "account.html", ctx, title="My account", nav="account", errors={})


@router.post("/account/password")
def account_password(request: Request, ctx: AdminContext = Depends(require("dashboard")),
                     form=Depends(admin_form), db: Session = Depends(get_db)):
    check_csrf(form, ctx)
    user = db.get(User, ctx.user.id)
    current = form.get("current_password") or ""
    new = form.get("new_password") or ""
    confirm = form.get("confirm_password") or ""
    errors: dict[str, str] = {}
    if not verify_password(user.password_hash, current):
        errors["current_password"] = "Your current password is incorrect."
    problems = password_problems(new, user.email)
    if problems:
        errors["new_password"] = " ".join(problems)
    elif new != confirm:
        errors["confirm_password"] = "The two new passwords don't match."
    if errors:
        return admin_render(request, "account.html", ctx, title="My account", nav="account", errors=errors,
                            status_code=422)
    user.password_hash = hash_password(new)
    user.password_changed_at = utcnow()
    revoke_user_sessions(db, user.id, keep_session_id=ctx.session.id)
    audit(db, request, ctx, "password_changed", "Changed own password", "user", user.id)
    db.commit()
    return redirect("/admin/account", "Your password has been changed. Other devices have been signed out.")


# --------------------------------------------------------------------------- users (admin only)
def _active_admins(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(User).where(User.role == "admin", User.is_active)) or 0


@router.get("/users", name="admin_users")
def users_list(request: Request, ctx: AdminContext = Depends(require("users")), db: Session = Depends(get_db)):
    users = db.scalars(select(User).order_by(User.is_active.desc(), User.full_name)).all()
    return admin_render(request, "users_list.html", ctx, title="Users", nav="users", users=users, roles=ROLES)


@router.get("/users/new")
def user_new(request: Request, ctx: AdminContext = Depends(require("users"))):
    return admin_render(request, "user_form.html", ctx, title="Add a user", nav="users", target=None,
                        values={"role": "hr", "is_active": "1"}, errors={}, roles=ROLES)


@router.post("/users/new")
def user_create(request: Request, ctx: AdminContext = Depends(require("users")), form=Depends(admin_form),
                db: Session = Depends(get_db)):
    check_csrf(form, ctx)
    values = {k: text(form, k) for k in ("full_name", "email", "role")}
    errors: dict[str, str] = {}
    if not 2 <= len(values["full_name"]) <= 120:
        errors["full_name"] = "Please enter the person's name."
    try:
        values["email"] = str(_email.validate_python(values["email"])).lower()
    except ValidationError:
        errors["email"] = "Please enter a valid email address."
    if "email" not in errors and db.scalar(select(User.id).where(func.lower(User.email) == values["email"])):
        errors["email"] = "A user with this email address already exists."
    if values["role"] not in ROLES:
        errors["role"] = "Please choose a role."
    password = form.get("password") or ""
    problems = password_problems(password, values["email"])
    if problems:
        errors["password"] = " ".join(problems)
    if errors:
        return admin_render(request, "user_form.html", ctx, title="Add a user", nav="users", target=None,
                            values=values, errors=errors, roles=ROLES, status_code=422)
    user = User(full_name=values["full_name"], email=values["email"], role=values["role"],
                password_hash=hash_password(password), is_active=True)
    db.add(user)
    db.flush()
    audit(db, request, ctx, "user_created", f"Added {user.full_name} ({user.role_label})", "user", user.id)
    db.commit()
    return redirect("/admin/users", f"{user.full_name} can now sign in. Share the temporary password securely.")


@router.get("/users/{user_id}")
def user_edit(request: Request, user_id: int, ctx: AdminContext = Depends(require("users")),
              db: Session = Depends(get_db)):
    target = db.get(User, user_id)
    if target is None:
        return redirect("/admin/users", "That user no longer exists.", "error")
    values = {"full_name": target.full_name, "email": target.email, "role": target.role,
              "is_active": "1" if target.is_active else ""}
    return admin_render(request, "user_form.html", ctx, title=f"Edit {target.full_name}", nav="users",
                        target=target, values=values, errors={}, roles=ROLES)


@router.post("/users/{user_id}")
def user_update(request: Request, user_id: int, ctx: AdminContext = Depends(require("users")),
                form=Depends(admin_form), db: Session = Depends(get_db)):
    check_csrf(form, ctx)
    target = db.get(User, user_id)
    if target is None:
        return redirect("/admin/users", "That user no longer exists.", "error")
    values = {"full_name": text(form, "full_name"), "email": target.email, "role": text(form, "role"),
              "is_active": "1" if form.get("is_active") == "1" else ""}
    errors: dict[str, str] = {}
    if not 2 <= len(values["full_name"]) <= 120:
        errors["full_name"] = "Please enter the person's name."
    if values["role"] not in ROLES:
        errors["role"] = "Please choose a role."
    demoting = target.role == "admin" and (values["role"] != "admin" or not values["is_active"])
    if demoting and target.is_active and _active_admins(db) <= 1:
        errors["role"] = "This is the only active administrator. Add another administrator first."
    if target.id == ctx.user.id and not values["is_active"]:
        errors["is_active"] = "You can't deactivate your own account."
    new_password = form.get("new_password") or ""
    if new_password:
        problems = password_problems(new_password, target.email)
        if problems:
            errors["new_password"] = " ".join(problems)
    if errors:
        return admin_render(request, "user_form.html", ctx, title=f"Edit {target.full_name}", nav="users",
                            target=target, values=values, errors=errors, roles=ROLES, status_code=422)
    changes = []
    role_changed = target.role != values["role"]
    if target.full_name != values["full_name"]:
        changes.append("name")
    if role_changed:
        changes.append(f"role → {ROLES[values['role']]}")
    if target.is_active != bool(values["is_active"]):
        changes.append("activated" if values["is_active"] else "deactivated")
    target.full_name, target.role, target.is_active = values["full_name"], values["role"], bool(values["is_active"])
    if new_password:
        target.password_hash = hash_password(new_password)
        target.password_changed_at = utcnow()
        target.failed_logins, target.locked_until = 0, None
        changes.append("password reset")
    if new_password or not target.is_active or role_changed:
        keep = ctx.session.id if target.id == ctx.user.id else None
        revoke_user_sessions(db, target.id, keep_session_id=keep)
    audit(db, request, ctx, "user_updated", f"Updated {target.full_name}: {', '.join(changes) or 'no changes'}",
          "user", target.id)
    db.commit()
    return redirect("/admin/users", f"Saved changes for {target.full_name}.")


# --------------------------------------------------------------------------- activity log
@router.get("/activity", name="admin_activity")
def activity(request: Request, page: int = 1, ctx: AdminContext = Depends(require("activity")),
             db: Session = Depends(get_db)):
    per_page = 50
    page = max(1, min(page, 1000))
    total = db.scalar(select(func.count()).select_from(AuditLog)) or 0
    entries = db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
                         .offset((page - 1) * per_page).limit(per_page)).all()
    pages = max(1, (total + per_page - 1) // per_page)
    return admin_render(request, "activity.html", ctx, title="Activity log", nav="activity", entries=entries,
                        page=page, pages=pages, total=total)
