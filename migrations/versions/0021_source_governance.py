"""Add operator-reviewed source governance and source observation timestamps."""
import sqlalchemy as sa
from alembic import op

revision = "0021_source_governance"
down_revision = "0020_feed_fetch_audits"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "evidence_records",
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "source_governance",
        sa.Column(
            "provider_key",
            sa.String(80),
            sa.ForeignKey("source_registry.provider_key"),
            primary_key=True,
        ),
        sa.Column("trust_tier", sa.String(40), nullable=False, server_default="unknown"),
        sa.Column("license_status", sa.String(24), nullable=False, server_default="unknown"),
        sa.Column("timestamp_semantics", sa.String(32), nullable=False, server_default="unknown"),
        sa.Column("supported_entity_types", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("freshness_seconds", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("policy_version", sa.String(40), nullable=False),
        sa.Column("reviewed_by", sa.String(160), nullable=False),
        sa.Column("review_reference", sa.String(500), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("source_governance")
    op.drop_column("evidence_records", "observed_at")
