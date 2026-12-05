"""Add an optimistic version to the local campaign mirror."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_campaign_version"
down_revision: str | None = "0002_payload_hash"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "campaign_mirrors",
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
    )
    op.alter_column("campaign_mirrors", "version", server_default=None)


def downgrade() -> None:
    op.drop_column("campaign_mirrors", "version")
