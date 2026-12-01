"""Create initial evidence, player crosswalk and conflict tables."""

from alembic import op
import sqlalchemy as sa

revision = "0001_integrity_tables"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "evidence_records",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("entity_type", sa.String(40), nullable=False),
        sa.Column("entity_id", sa.String(160), nullable=False),
        sa.Column("category", sa.String(40), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("provider", sa.String(80), nullable=False),
        sa.Column("provider_record_id", sa.String(160), nullable=False),
        sa.Column("state", sa.String(20), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_url", sa.String(500)),
        sa.Column("payload_sha256", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_evidence_entity_category",
        "evidence_records",
        ["entity_type", "entity_id", "category"],
    )
    op.create_table(
        "player_identity_crosswalk",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("provider", sa.String(80), nullable=False),
        sa.Column("provider_player_id", sa.String(160), nullable=False),
        sa.Column("canonical_player_id", sa.String(160), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("provider", "provider_player_id", name="uq_provider_player"),
    )
    op.create_table(
        "evidence_conflicts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("entity_type", sa.String(40), nullable=False),
        sa.Column("entity_id", sa.String(160), nullable=False),
        sa.Column("category", sa.String(40), nullable=False),
        sa.Column("values", sa.JSON(), nullable=False),
        sa.Column("providers", sa.JSON(), nullable=False),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.Column("resolution_note", sa.Text()),
    )


def downgrade() -> None:
    op.drop_table("evidence_conflicts")
    op.drop_table("player_identity_crosswalk")
    op.drop_index("ix_evidence_entity_category", table_name="evidence_records")
    op.drop_table("evidence_records")
