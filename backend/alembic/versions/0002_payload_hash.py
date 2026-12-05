"""Store a hash with each create idempotency key."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_payload_hash"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "sync_operations",
        sa.Column("payload_hash", sa.String(length=64), nullable=False, server_default=""),
    )
    op.alter_column("sync_operations", "payload_hash", server_default=None)


def downgrade() -> None:
    op.drop_column("sync_operations", "payload_hash")
