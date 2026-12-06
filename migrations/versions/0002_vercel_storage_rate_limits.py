"""Serverless hosting support: external image URLs and a shared rate-limit table.

* media.url / media.small_url: full URLs for images kept in Vercel Blob (empty for files
  in MEDIA_DIR, which keep being served at /media/<name>);
* rate_limit_hits: contact-form and sign-in limits shared by all app instances.

Revision ID: 0002_vercel_storage_rate_limits
Revises: 0001_initial
Create Date: 2026-11-16
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_vercel_storage_rate_limits"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("media") as batch:
        batch.add_column(sa.Column("url", sa.String(500), nullable=True))
        batch.add_column(sa.Column("small_url", sa.String(500), nullable=True))
    op.create_table(
        "rate_limit_hits",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("bucket", sa.String(40), nullable=False),
        sa.Column("key", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_rate_limit_hits_lookup", "rate_limit_hits", ["bucket", "key", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_rate_limit_hits_lookup", table_name="rate_limit_hits")
    op.drop_table("rate_limit_hits")
    with op.batch_alter_table("media") as batch:
        batch.drop_column("small_url")
        batch.drop_column("url")
