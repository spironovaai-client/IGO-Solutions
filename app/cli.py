"""Command-line tasks.

  python -m app.cli init-db                      apply migrations + import starter News/Careers once
                                                 (also the Vercel build step, see pyproject.toml)
  python -m app.cli create-user --email … --name … --role admin|hr
  python -m app.cli set-password --email …
  python -m app.cli list-users
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys

from sqlalchemy import func, select


def _password(prompt_twice: bool = True) -> str:
    env = os.environ.get("IGO_ADMIN_PASSWORD")
    if env:
        return env
    if not sys.stdin.isatty():
        return sys.stdin.readline().rstrip("\n")
    first = getpass.getpass("Password (12+ characters): ")
    if prompt_twice and getpass.getpass("Repeat password: ") != first:
        sys.exit("Passwords did not match.")
    return first


def main(argv: list[str] | None = None) -> int:
    from app import db as database
    from app.config import get_settings

    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init-db", help="apply migrations and import starter content")
    cu = sub.add_parser("create-user", help="create an admin or HR user")
    cu.add_argument("--email", required=True)
    cu.add_argument("--name", required=True)
    cu.add_argument("--role", choices=["admin", "hr"], default="admin")
    sp = sub.add_parser("set-password", help="reset a user's password and unlock the account")
    sp.add_argument("--email", required=True)
    sub.add_parser("list-users")
    args = parser.parse_args(argv)

    settings = get_settings()
    database.init_engine(settings.database_url)

    if args.cmd == "init-db":
        from app.migrate import run_migrations
        from app.services.db_content import seed_if_empty
        # Neon (via Vercel) also provides a direct, non-pooled address; schema changes use it.
        run_migrations(os.environ.get("DATABASE_URL_UNPOOLED") or None)
        with database.session_scope() as session:
            added = seed_if_empty(session)
        print(f"Database ready. Imported {added['news']} news article(s), {added['jobs']} vacancy(ies) "
              f"and {added['leaders']} leadership profile(s).")
        return 0

    from app.admin.auth import hash_password, password_problems, revoke_user_sessions
    from app.models import User

    with database.session_scope() as session:
        if args.cmd == "list-users":
            for u in session.scalars(select(User).order_by(User.email)):
                print(f"{u.email:40} {u.role_label:14} {'active' if u.is_active else 'inactive'}")
            return 0
        email = args.email.strip().lower()
        user = session.scalar(select(User).where(func.lower(User.email) == email))
        if args.cmd == "create-user":
            if user:
                sys.exit(f"A user with email {email} already exists.")
            password = _password()
            problems = password_problems(password, email)
            if problems:
                sys.exit(" ".join(problems))
            session.add(User(email=email, full_name=args.name.strip(), role=args.role,
                             password_hash=hash_password(password)))
            print(f"Created {args.role} user {email}.")
        elif args.cmd == "set-password":
            if not user:
                sys.exit(f"No user with email {email}.")
            password = _password()
            problems = password_problems(password, email)
            if problems:
                sys.exit(" ".join(problems))
            user.password_hash = hash_password(password)
            user.failed_logins, user.locked_until, user.is_active = 0, None, True
            revoke_user_sessions(session, user.id)
            print(f"Password updated for {email}; the account is active and unlocked.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
