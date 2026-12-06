"""Leadership profiles, managed in the admin dashboard by Admin and HR.

Revision ID: 0003_leadership
Revises: 0002_vercel_storage_rate_limits
Create Date: 2026-11-16
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0003_leadership"
down_revision = "0002_vercel_storage_rate_limits"
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "leaders",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("role", sa.String(120), nullable=False),
        sa.Column("team", sa.String(20), nullable=False, server_default="leadership"),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("bio", sa.Text(), nullable=False),
        sa.Column("focus_areas", JSON, nullable=False),
        sa.Column("projects", JSON, nullable=False),
        sa.Column("previous_roles", JSON, nullable=False),
        sa.Column("education", JSON, nullable=False),
        sa.Column("recognition", JSON, nullable=False),
        sa.Column("linkedin_url", sa.String(300), nullable=True),
        sa.Column("photo_id", sa.Integer(), sa.ForeignKey("media.id", ondelete="SET NULL"), nullable=True),
        sa.Column("photo_static", sa.String(200), nullable=True),
        sa.Column("photo_alt", sa.String(200), nullable=True),
        sa.Column("photo_x", sa.Integer(), nullable=False, server_default="50"),
        sa.Column("photo_y", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("photo_zoom", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("slug", sa.String(120), nullable=False),
        sa.Column("status", sa.String(12), nullable=False, server_default="draft"),
        sa.Column("published_at", TS, nullable=True),
        sa.Column("deleted_at", TS, nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("seo_title", sa.String(120), nullable=True),
        sa.Column("seo_description", sa.String(170), nullable=True),
        sa.Column("legacy_urls", JSON, nullable=False),
        sa.Column("sources", JSON, nullable=False),
        sa.Column("pending", JSON, nullable=False),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("updated_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
    )
    op.create_index("ix_leaders_slug", "leaders", ["slug"], unique=True)
    op.create_index("ix_leaders_deleted_at", "leaders", ["deleted_at"])


def downgrade() -> None:
    op.drop_index("ix_leaders_deleted_at", table_name="leaders")
    op.drop_index("ix_leaders_slug", table_name="leaders")
    op.drop_table("leaders")
