"""Initial mirror and journal tables."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _ts(name: str) -> sa.Column[sa.DateTime]:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        server_default=sa.func.now(),
        nullable=False,
    )


def upgrade() -> None:
    op.create_table(
        "campaign_mirrors",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("geo", sa.String(length=2), nullable=True),
        sa.Column("seed_offer_id", sa.Integer(), nullable=True),
        sa.Column("keitaro_campaign_id", sa.Integer(), nullable=True),
        sa.Column("domain_id", sa.Integer(), nullable=True),
        sa.Column("domain_binding_confirmed", sa.Boolean(), nullable=False),
        sa.Column("group_id", sa.Integer(), nullable=True),
        sa.Column("traffic_source_id", sa.Integer(), nullable=True),
        sa.Column("alias", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        _ts("created_at"),
        _ts("updated_at"),
        sa.CheckConstraint(
            "status in ('partial', 'ready', 'needs_attention')",
            name="ck_campaign_mirrors_status",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("alias"),
        sa.UniqueConstraint("keitaro_campaign_id"),
    )
    op.create_table(
        "stream_mirrors",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("campaign_id", sa.Uuid(), nullable=False),
        sa.Column("keitaro_stream_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("stream_type", sa.String(length=16), nullable=False),
        sa.Column("schema_name", sa.String(length=16), nullable=False),
        sa.Column("action_type", sa.String(length=64), nullable=False),
        sa.Column("action_payload", sa.Text(), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("filters", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("remote_fingerprint", sa.String(length=64), nullable=False),
        _ts("created_at"),
        _ts("updated_at"),
        sa.CheckConstraint(
            "schema_name in ('redirect', 'landings', 'action')",
            name="ck_stream_mirrors_schema",
        ),
        sa.CheckConstraint(
            "stream_type in ('forced', 'regular', 'default')",
            name="ck_stream_mirrors_type",
        ),
        sa.ForeignKeyConstraint(["campaign_id"], ["campaign_mirrors.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("campaign_id", "keitaro_stream_id", name="uq_stream_remote_id"),
    )
    op.create_index("ix_stream_mirrors_campaign_id", "stream_mirrors", ["campaign_id"])
    op.create_table(
        "offer_links",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("stream_id", sa.Uuid(), nullable=False),
        sa.Column("offer_id", sa.Integer(), nullable=False),
        sa.Column("offer_name", sa.String(length=500), nullable=False),
        sa.Column("share", sa.Integer(), nullable=False),
        sa.Column("pinned", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("sync_state", sa.String(length=32), nullable=False),
        sa.Column("creation_order", sa.Integer(), nullable=False),
        sa.Column("keitaro_link_id", sa.Integer(), nullable=True),
        _ts("created_at"),
        _ts("updated_at"),
        sa.CheckConstraint("share >= 0", name="ck_offer_links_share_nonneg"),
        sa.CheckConstraint(
            "status in ('active', 'removed', 'disabled')",
            name="ck_offer_links_status",
        ),
        sa.ForeignKeyConstraint(["stream_id"], ["stream_mirrors.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("stream_id", "creation_order", name="uq_offer_links_order"),
        sa.UniqueConstraint("stream_id", "offer_id", name="uq_offer_links_offer"),
    )
    op.create_index("ix_offer_links_stream_id", "offer_links", ["stream_id"])
    op.create_table(
        "sync_operations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("idempotency_key", sa.String(length=200), nullable=False),
        sa.Column("campaign_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("steps", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        _ts("created_at"),
        _ts("updated_at"),
        sa.CheckConstraint(
            "status in ('running', 'succeeded', 'failed', 'needs_attention')",
            name="ck_sync_operations_status",
        ),
        sa.ForeignKeyConstraint(["campaign_id"], ["campaign_mirrors.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key"),
    )


def downgrade() -> None:
    op.drop_table("sync_operations")
    op.drop_index("ix_offer_links_stream_id", table_name="offer_links")
    op.drop_table("offer_links")
    op.drop_index("ix_stream_mirrors_campaign_id", table_name="stream_mirrors")
    op.drop_table("stream_mirrors")
    op.drop_table("campaign_mirrors")
