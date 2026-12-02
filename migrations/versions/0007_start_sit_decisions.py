"""Add immutable paired start/sit decisions and outcomes."""

import sqlalchemy as sa
from alembic import op

revision = "0007_start_sit_decisions"
down_revision = "0006_prediction_proof"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "start_sit_decisions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(160), nullable=False),
        sa.Column("decision_key", sa.String(200), nullable=False),
        sa.Column("league_id", sa.String(160), nullable=False),
        sa.Column("league_configuration_hash", sa.String(64), nullable=False),
        sa.Column("league_truth_verified", sa.Boolean(), nullable=False),
        sa.Column("season", sa.Integer(), nullable=False),
        sa.Column("week", sa.Integer(), nullable=False),
        sa.Column("season_type", sa.String(8), nullable=False, server_default="REG"),
        sa.Column("lineup_slot", sa.String(24), nullable=False),
        sa.Column("scoring_format", sa.String(40), nullable=False),
        sa.Column("recommended_player_id", sa.String(160), nullable=False),
        sa.Column("alternative_player_id", sa.String(160), nullable=False),
        sa.Column("recommended_position", sa.String(8)),
        sa.Column("alternative_position", sa.String(8)),
        sa.Column("recommended_eligibility_verified", sa.Boolean(), nullable=False),
        sa.Column("alternative_eligibility_verified", sa.Boolean(), nullable=False),
        sa.Column("recommended_projected_points", sa.Float(), nullable=False),
        sa.Column("alternative_projected_points", sa.Float(), nullable=False),
        sa.Column("confidence", sa.Float()),
        sa.Column("model_version", sa.String(80), nullable=False),
        sa.Column("roster_snapshot", sa.JSON(), nullable=False),
        sa.Column("evidence_snapshot", sa.JSON(), nullable=False),
        sa.Column("decision_digest", sa.String(64), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lock_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recommended_kickoff_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("alternative_kickoff_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("owner_id", "decision_key", name="uq_start_sit_owner_key"),
    )
    op.create_index(
        "ix_start_sit_scope",
        "start_sit_decisions",
        ["owner_id", "season", "week", "league_id"],
    )
    op.create_table(
        "start_sit_decision_outcomes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "decision_id",
            sa.String(36),
            sa.ForeignKey("start_sit_decisions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("recommended_actual_points", sa.Float(), nullable=False),
        sa.Column("alternative_actual_points", sa.Float(), nullable=False),
        sa.Column("recommended_actual_source", sa.String(120), nullable=False),
        sa.Column("alternative_actual_source", sa.String(120), nullable=False),
        sa.Column("recommended_source_record_id", sa.String(200), nullable=False),
        sa.Column("alternative_source_record_id", sa.String(200), nullable=False),
        sa.Column("recommended_retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("alternative_retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scored_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("decision_id", name="uq_start_sit_outcome_once"),
    )
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        for table in ("start_sit_decisions", "start_sit_decision_outcomes"):
            op.execute(
                f"CREATE TRIGGER dna_{table}_no_update BEFORE UPDATE ON {table} "
                "BEGIN SELECT RAISE(ABORT, 'start/sit proof records are immutable'); END"
            )
            op.execute(
                f"CREATE TRIGGER dna_{table}_no_delete BEFORE DELETE ON {table} "
                "BEGIN SELECT RAISE(ABORT, 'start/sit proof records are immutable'); END"
            )
    elif dialect == "postgresql":
        op.execute(
            """
            CREATE FUNCTION dna_reject_start_sit_mutation() RETURNS trigger AS $dna$
            BEGIN
                RAISE EXCEPTION 'start/sit proof records are immutable';
            END;
            $dna$ LANGUAGE plpgsql
            """
        )
        for table in ("start_sit_decisions", "start_sit_decision_outcomes"):
            op.execute(
                f"CREATE TRIGGER dna_{table}_immutable BEFORE UPDATE OR DELETE ON {table} "
                "FOR EACH ROW EXECUTE FUNCTION dna_reject_start_sit_mutation()"
            )


def downgrade() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        for table in ("start_sit_decisions", "start_sit_decision_outcomes"):
            op.execute(f"DROP TRIGGER IF EXISTS dna_{table}_no_update")
            op.execute(f"DROP TRIGGER IF EXISTS dna_{table}_no_delete")
    elif dialect == "postgresql":
        for table in ("start_sit_decisions", "start_sit_decision_outcomes"):
            op.execute(f"DROP TRIGGER IF EXISTS dna_{table}_immutable ON {table}")
        op.execute("DROP FUNCTION IF EXISTS dna_reject_start_sit_mutation()")
    op.drop_table("start_sit_decision_outcomes")
    op.drop_index("ix_start_sit_scope", table_name="start_sit_decisions")
    op.drop_table("start_sit_decisions")
