"""Persist hashed, tenant-bound, single-use OAuth state values."""

import sqlalchemy as sa
from alembic import op

revision = "0004_oauth_state"
down_revision = "0003_evidence_idempotency"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "oauth_states",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("state_sha256", sa.String(64), nullable=False, unique=True),
        sa.Column("owner_id", sa.String(160), nullable=False),
        sa.Column("provider", sa.String(40), nullable=False),
        sa.Column("redirect_uri", sa.String(500), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
    )
    op.create_index(
        "ix_oauth_state_owner_provider", "oauth_states", ["owner_id", "provider"]
    )


def downgrade() -> None:
    op.drop_index("ix_oauth_state_owner_provider", table_name="oauth_states")
    op.drop_table("oauth_states")
