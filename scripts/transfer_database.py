"""Copy all website data from one database to another.

Typical uses
  # local SQLite file  ->  PostgreSQL from .env
  python scripts/transfer_database.py --source sqlite:///var/igo.db
  # local PostgreSQL   ->  a hosted database (Neon, Supabase, …)
  python scripts/transfer_database.py --source "$DATABASE_URL" --target "postgresql://…"

What it does
* creates/updates the schema on the target (Alembic migrations);
* refuses to run if the target already has content, unless --replace is given;
* copies users, media, news, vacancies, leadership profiles and the activity log, keeping their ids
  (admin sessions are not copied: everyone signs in again);
* resets PostgreSQL id sequences and bumps the content version;
* verifies row counts afterwards.
Uploaded image files live in MEDIA_DIR and are not touched by this script.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sqlalchemy import delete, func, insert, select, text  # noqa: E402

from app import models  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import make_engine, normalize_url  # noqa: E402
from app.migrate import run_migrations  # noqa: E402

# Parents before children (foreign keys).
TABLES = [models.User.__table__, models.MediaFile.__table__, models.NewsRecord.__table__,
          models.JobRecord.__table__, models.LeaderRecord.__table__, models.AuditLog.__table__]


def mask(url: str) -> str:
    if "@" in url and "://" in url:
        scheme, rest = url.split("://", 1)
        creds, host = rest.rsplit("@", 1)
        return f"{scheme}://{creds.split(':')[0]}:***@{host}"
    return url


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", required=True, help="database URL to copy from")
    ap.add_argument("--target", default=None, help="database URL to copy to (default: DATABASE_URL from .env)")
    ap.add_argument("--replace", action="store_true", help="delete existing content on the target first")
    args = ap.parse_args()

    source_url = normalize_url(args.source)
    target_url = normalize_url(args.target or get_settings().database_url)
    if source_url == target_url:
        sys.exit("Source and target are the same database.")
    print(f"source: {mask(source_url)}\ntarget: {mask(target_url)}")

    run_migrations(target_url)
    src, dst = make_engine(source_url), make_engine(target_url)

    with dst.begin() as conn:
        existing = {t.name: conn.scalar(select(func.count()).select_from(t)) for t in TABLES}
        if any(existing.values()) and not args.replace:
            sys.exit(f"Target already has data {existing}. Re-run with --replace to overwrite it.")
        conn.execute(delete(models.AdminSession.__table__))
        for table in reversed(TABLES):
            conn.execute(delete(table))

    copied: dict[str, int] = {}
    with src.connect() as s_conn, dst.begin() as d_conn:
        for table in TABLES:
            rows = [dict(r._mapping) for r in s_conn.execute(select(table))]
            if rows:
                d_conn.execute(insert(table), rows)
            copied[table.name] = len(rows)
        src_version = s_conn.scalar(select(models.ContentState.version).where(models.ContentState.id == 1)) or 1
        dst_version = d_conn.scalar(select(models.ContentState.version).where(models.ContentState.id == 1)) or 1
        d_conn.execute(models.ContentState.__table__.update().where(models.ContentState.id == 1)
                       .values(version=max(src_version, dst_version) + 1))
        if dst.dialect.name == "postgresql":
            for table in TABLES:
                d_conn.execute(text(
                    f"SELECT setval(pg_get_serial_sequence('{table.name}', 'id'), "
                    f"COALESCE((SELECT MAX(id) FROM {table.name}), 1), "
                    f"(SELECT MAX(id) FROM {table.name}) IS NOT NULL)"))

    with dst.connect() as conn:
        for table in TABLES:
            n = conn.scalar(select(func.count()).select_from(table))
            status = "ok" if n == copied[table.name] else "MISMATCH"
            print(f"  {table.name:15} {copied[table.name]:5} copied  {n:5} on target  {status}")
            if status != "ok":
                return 1
    src.dispose()
    dst.dispose()
    print("Done. Admin sessions were not copied: everyone signs in again with their existing password.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
