"""Add immutable source forecast outcome evaluations."""
import sqlalchemy as sa
from alembic import op
revision = "0017_source_forecast_evaluations"
down_revision = "0016_nfl_storyline_claims"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table(
        "source_forecast_evaluations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("claim_id", sa.String(36), sa.ForeignKey("source_claims.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("source_key", sa.String(80), nullable=False),
        sa.Column("publisher_name", sa.String(160), nullable=False),
        sa.Column("author_name", sa.String(160)),
        sa.Column("category", sa.String(80), nullable=False),
        sa.Column("horizon_bucket", sa.String(24), nullable=False),
        sa.Column("forecast_probability", sa.Float(), nullable=False),
        sa.Column("baseline_probability", sa.Float()),
        sa.Column("actual_outcome", sa.Boolean(), nullable=False),
        sa.Column("outcome_definition_version", sa.String(80), nullable=False),
        sa.Column("target_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("claim_id", name="uq_source_forecast_evaluation_claim"),
    )
    op.create_index("ix_source_forecast_scorecard", "source_forecast_evaluations", ["source_key", "author_name", "category", "horizon_bucket", "resolved_at"])
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        op.execute("CREATE TRIGGER dna_source_forecast_evaluations_no_update BEFORE UPDATE ON source_forecast_evaluations BEGIN SELECT RAISE(ABORT, 'source_forecast_evaluations is append-only'); END")
        op.execute("CREATE TRIGGER dna_source_forecast_evaluations_no_delete BEFORE DELETE ON source_forecast_evaluations BEGIN SELECT RAISE(ABORT, 'source_forecast_evaluations is append-only'); END")
    elif dialect == "postgresql":
        op.execute("CREATE FUNCTION dna_reject_source_forecast_evaluation_mutation() RETURNS trigger AS $dna$ BEGIN RAISE EXCEPTION 'source_forecast_evaluations is append-only'; END; $dna$ LANGUAGE plpgsql")
        op.execute("CREATE TRIGGER dna_source_forecast_evaluations_immutable BEFORE UPDATE OR DELETE ON source_forecast_evaluations FOR EACH ROW EXECUTE FUNCTION dna_reject_source_forecast_evaluation_mutation()")

def downgrade():
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS dna_source_forecast_evaluations_no_update")
        op.execute("DROP TRIGGER IF EXISTS dna_source_forecast_evaluations_no_delete")
    elif dialect == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS dna_source_forecast_evaluations_immutable ON source_forecast_evaluations")
        op.execute("DROP FUNCTION IF EXISTS dna_reject_source_forecast_evaluation_mutation()")
    op.drop_index("ix_source_forecast_scorecard", table_name="source_forecast_evaluations")
    op.drop_table("source_forecast_evaluations")
