"""Add tenant-scoped encrypted OAuth token vault."""

import sqlalchemy as sa
from alembic import op

revision = "0005_oauth_token_vault"
down_revision = "0004_oauth_state"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "oauth_tokens",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(160), nullable=False),
        sa.Column("provider", sa.String(40), nullable=False),
        sa.Column("provider_user_id", sa.String(160), nullable=False),
        sa.Column("access_token_ciphertext", sa.Text(), nullable=False),
        sa.Column("refresh_token_ciphertext", sa.Text()),
        sa.Column("token_type", sa.String(40), nullable=False, server_default="Bearer"),
        sa.Column("scopes", sa.JSON(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "owner_id", "provider", "provider_user_id", name="uq_oauth_token_tenant"
        ),
    )
    op.create_index(
        "ix_oauth_token_owner_provider", "oauth_tokens", ["owner_id", "provider"]
    )


def downgrade() -> None:
    op.drop_index("ix_oauth_token_owner_provider", table_name="oauth_tokens")
    op.drop_table("oauth_tokens")
