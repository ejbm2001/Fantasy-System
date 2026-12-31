"""Record immutable source governance policy revision history."""
import sqlalchemy as sa
from alembic import op

revision = "0022_source_governance_events"
down_revision = "0021_source_governance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "source_governance_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "provider_key",
            sa.String(80),
            sa.ForeignKey("source_registry.provider_key", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("policy_version", sa.String(40), nullable=False),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("policy_snapshot", sa.JSON(), nullable=False),
        sa.Column("reviewed_by", sa.String(160), nullable=False),
        sa.Column("review_reference", sa.String(500), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("provider_key", "policy_version", name="uq_source_governance_event_version"),
    )
    op.create_index(
        "ix_source_governance_events_provider_recorded",
        "source_governance_events",
        ["provider_key", "recorded_at"],
    )
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        op.execute(
            "CREATE TRIGGER dna_source_governance_events_no_update "
            "BEFORE UPDATE ON source_governance_events "
            "BEGIN SELECT RAISE(ABORT, 'source governance history is immutable'); END"
        )
        op.execute(
            "CREATE TRIGGER dna_source_governance_events_no_delete "
            "BEFORE DELETE ON source_governance_events "
            "BEGIN SELECT RAISE(ABORT, 'source governance history is immutable'); END"
        )
    elif dialect == "postgresql":
        op.execute(
            """
            CREATE FUNCTION dna_reject_source_governance_event_mutation() RETURNS trigger AS $dna$
            BEGIN
                RAISE EXCEPTION 'source governance history is immutable';
            END;
            $dna$ LANGUAGE plpgsql
            """
        )
        op.execute(
            "CREATE TRIGGER dna_source_governance_events_immutable "
            "BEFORE UPDATE OR DELETE ON source_governance_events "
            "FOR EACH ROW EXECUTE FUNCTION dna_reject_source_governance_event_mutation()"
        )


def downgrade() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS dna_source_governance_events_no_update")
        op.execute("DROP TRIGGER IF EXISTS dna_source_governance_events_no_delete")
    elif dialect == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS dna_source_governance_events_immutable ON source_governance_events")
        op.execute("DROP FUNCTION IF EXISTS dna_reject_source_governance_event_mutation()")
    op.drop_index("ix_source_governance_events_provider_recorded", table_name="source_governance_events")
    op.drop_table("source_governance_events")
