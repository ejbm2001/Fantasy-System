"""Add immutable waiver add/drop decision proof records."""

import sqlalchemy as sa
from alembic import op

revision = "0008_waiver_decisions"
down_revision = "0007_start_sit_decisions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "waiver_decisions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(160), nullable=False),
        sa.Column("decision_key", sa.String(200), nullable=False),
        sa.Column("league_id", sa.String(160), nullable=False),
        sa.Column("league_configuration_hash", sa.String(64), nullable=False),
        sa.Column("season", sa.Integer(), nullable=False),
        sa.Column("week", sa.Integer(), nullable=False),
        sa.Column("add_player_id", sa.String(160), nullable=False),
        sa.Column("drop_player_id", sa.String(160), nullable=False),
        sa.Column("waiver_priority", sa.Integer()),
        sa.Column("move_intent", sa.String(20), nullable=False),
        sa.Column("short_term_weeks", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("model_version", sa.String(80), nullable=False),
        sa.Column("add_projected_points", sa.Float(), nullable=False),
        sa.Column("drop_projected_points", sa.Float(), nullable=False),
        sa.Column("roster_snapshot", sa.JSON(), nullable=False),
        sa.Column("evidence_snapshot", sa.JSON(), nullable=False),
        sa.Column("decision_digest", sa.String(64), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("waiver_deadline_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("owner_id", "decision_key", name="uq_waiver_owner_key"),
    )
    op.create_index(
        "ix_waiver_scope", "waiver_decisions", ["owner_id", "season", "week", "league_id"]
    )
    op.create_table(
        "waiver_decision_outcomes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "decision_id",
            sa.String(36),
            sa.ForeignKey("waiver_decisions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("acquisition_status", sa.String(20), nullable=False),
        sa.Column("acquisition_source", sa.String(120), nullable=False),
        sa.Column("acquisition_record_id", sa.String(200), nullable=False),
        sa.Column("horizon_weeks", sa.Integer(), nullable=False),
        sa.Column("add_actual_points", sa.Float()),
        sa.Column("drop_actual_points", sa.Float()),
        sa.Column("add_actual_source", sa.String(120)),
        sa.Column("drop_actual_source", sa.String(120)),
        sa.Column("add_source_record_id", sa.String(200)),
        sa.Column("drop_source_record_id", sa.String(200)),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scored_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("decision_id", "horizon_weeks", name="uq_waiver_outcome_horizon"),
    )
    op.create_index(
        "ix_waiver_outcome_decision", "waiver_decision_outcomes", ["decision_id", "horizon_weeks"]
    )
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        for table in ("waiver_decisions", "waiver_decision_outcomes"):
            op.execute(
                f"CREATE TRIGGER dna_{table}_no_update BEFORE UPDATE ON {table} "
                "BEGIN SELECT RAISE(ABORT, 'waiver proof records are immutable'); END"
            )
            op.execute(
                f"CREATE TRIGGER dna_{table}_no_delete BEFORE DELETE ON {table} "
                "BEGIN SELECT RAISE(ABORT, 'waiver proof records are immutable'); END"
            )
    elif dialect == "postgresql":
        op.execute(
            """
            CREATE FUNCTION dna_reject_waiver_mutation() RETURNS trigger AS $dna$
            BEGIN
                RAISE EXCEPTION 'waiver proof records are immutable';
            END;
            $dna$ LANGUAGE plpgsql
            """
        )
        for table in ("waiver_decisions", "waiver_decision_outcomes"):
            op.execute(
                f"CREATE TRIGGER dna_{table}_immutable BEFORE UPDATE OR DELETE ON {table} "
                "FOR EACH ROW EXECUTE FUNCTION dna_reject_waiver_mutation()"
            )


def downgrade() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        for table in ("waiver_decisions", "waiver_decision_outcomes"):
            op.execute(f"DROP TRIGGER IF EXISTS dna_{table}_no_update")
            op.execute(f"DROP TRIGGER IF EXISTS dna_{table}_no_delete")
    elif dialect == "postgresql":
        for table in ("waiver_decisions", "waiver_decision_outcomes"):
            op.execute(f"DROP TRIGGER IF EXISTS dna_{table}_immutable ON {table}")
        op.execute("DROP FUNCTION IF EXISTS dna_reject_waiver_mutation()")
    op.drop_index("ix_waiver_outcome_decision", table_name="waiver_decision_outcomes")
    op.drop_table("waiver_decision_outcomes")
    op.drop_index("ix_waiver_scope", table_name="waiver_decisions")
    op.drop_table("waiver_decisions")
