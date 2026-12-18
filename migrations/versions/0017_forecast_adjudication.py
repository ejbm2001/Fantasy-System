"""Add append-only forecast adjudication event history."""
import sqlalchemy as sa
from alembic import op

revision = "0017_forecast_adjudication"
down_revision = "0016_source_forecast_evaluations"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "forecast_adjudication_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("claim_id", sa.String(36), sa.ForeignKey("source_claims.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("evaluation_id", sa.String(36), sa.ForeignKey("source_forecast_evaluations.id", ondelete="RESTRICT")),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("actual_outcome", sa.Boolean()),
        sa.Column("outcome_definition_version", sa.String(80)),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("evidence_urls", sa.JSON(), nullable=False),
        sa.Column("reviewer", sa.String(160), nullable=False),
        sa.Column("supersedes_event_id", sa.String(36), sa.ForeignKey("forecast_adjudication_events.id", ondelete="RESTRICT")),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_forecast_adjudication_claim_time", "forecast_adjudication_events", ["claim_id", "recorded_at"])
    op.create_index("ix_forecast_adjudication_status_time", "forecast_adjudication_events", ["status", "recorded_at"])
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        op.execute("CREATE TRIGGER dna_forecast_adjudication_no_update BEFORE UPDATE ON forecast_adjudication_events BEGIN SELECT RAISE(ABORT, 'forecast_adjudication_events is append-only'); END")
        op.execute("CREATE TRIGGER dna_forecast_adjudication_no_delete BEFORE DELETE ON forecast_adjudication_events BEGIN SELECT RAISE(ABORT, 'forecast_adjudication_events is append-only'); END")
    elif dialect == "postgresql":
        op.execute("CREATE FUNCTION dna_reject_forecast_adjudication_mutation() RETURNS trigger AS $dna$ BEGIN RAISE EXCEPTION 'forecast_adjudication_events is append-only'; END; $dna$ LANGUAGE plpgsql")
        op.execute("CREATE TRIGGER dna_forecast_adjudication_immutable BEFORE UPDATE OR DELETE ON forecast_adjudication_events FOR EACH ROW EXECUTE FUNCTION dna_reject_forecast_adjudication_mutation()")


def downgrade():
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS dna_forecast_adjudication_no_update")
        op.execute("DROP TRIGGER IF EXISTS dna_forecast_adjudication_no_delete")
    elif dialect == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS dna_forecast_adjudication_immutable ON forecast_adjudication_events")
        op.execute("DROP FUNCTION IF EXISTS dna_reject_forecast_adjudication_mutation()")
    op.drop_index("ix_forecast_adjudication_status_time", table_name="forecast_adjudication_events")
    op.drop_index("ix_forecast_adjudication_claim_time", table_name="forecast_adjudication_events")
    op.drop_table("forecast_adjudication_events")
