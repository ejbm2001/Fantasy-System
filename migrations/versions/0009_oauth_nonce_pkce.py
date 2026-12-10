"""Add nonce and encrypted PKCE verifier to OAuth state records."""

import sqlalchemy as sa
from alembic import op

revision = "0009_oauth_nonce_pkce"
down_revision = "0008_waiver_decisions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("oauth_states", sa.Column("nonce_sha256", sa.String(64), nullable=True))
    op.add_column(
        "oauth_states",
        sa.Column("code_verifier_ciphertext", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("oauth_states", "code_verifier_ciphertext")
    op.drop_column("oauth_states", "nonce_sha256")
