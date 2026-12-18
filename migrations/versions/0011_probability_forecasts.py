"""Add immutable explicit binary probability forecasts and sourced outcomes."""

import sqlalchemy as sa
from alembic import op

revision = "0011_probability_forecasts"
down_revision = "0010_league_roster_eligibility"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "probability_forecasts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(160), nullable=False),
        sa.Column("forecast_key", sa.String(200), nullable=False),
        sa.Column("league_id", sa.String(160)),
        sa.Column("season", sa.Integer()),
        sa.Column("week", sa.Integer()),
        sa.Column("season_type", sa.String(8)),
        sa.Column("event_type", sa.String(48), nullable=False),
        sa.Column("event_definition_version", sa.String(40), nullable=False),
        sa.Column("event_description", sa.String(500), nullable=False),
        sa.Column("subject_type", sa.String(32), nullable=False),
        sa.Column("subject_id", sa.String(160), nullable=False),
        sa.Column("probability", sa.Float(), nullable=False),
        sa.Column("model_version", sa.String(80), nullable=False),
        sa.Column("evidence_snapshot", sa.JSON(), nullable=False),
        sa.Column("forecast_digest", sa.String(64), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lock_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("event_cutoff_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("owner_id", "forecast_key", name="uq_probability_owner_key"),
    )
    op.create_index(
        "ix_probability_scope", "probability_forecasts",
        ["owner_id", "event_type", "season", "week"],
    )
    op.create_index(
        "ix_probability_subject", "probability_forecasts",
        ["subject_type", "subject_id", "event_cutoff_at"],
    )
    op.create_table(
        "probability_outcomes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "forecast_id", sa.String(36),
            sa.ForeignKey("probability_forecasts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("actual_outcome", sa.Boolean(), nullable=False),
        sa.Column("actual_source", sa.String(120), nullable=False),
        sa.Column("source_record_id", sa.String(200), nullable=False),
        sa.Column("finality_policy", sa.String(80), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scored_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("forecast_id", name="uq_probability_outcome_once"),
        sa.UniqueConstraint("actual_source", "source_record_id", name="uq_probability_source_record"),
    )
    op.create_index(
        "ix_probability_outcome_source", "probability_outcomes",
        ["actual_source", "retrieved_at"],
    )
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        for table in ("probability_forecasts", "probability_outcomes"):
            op.execute(
                f"CREATE TRIGGER dna_{table}_no_update BEFORE UPDATE ON {table} "
                "BEGIN SELECT RAISE(ABORT, 'probability proof records are immutable'); END"
            )
            op.execute(
                f"CREATE TRIGGER dna_{table}_no_delete BEFORE DELETE ON {table} "
                "BEGIN SELECT RAISE(ABORT, 'probability proof records are immutable'); END"
            )
    elif dialect == "postgresql":
        op.execute("""
            CREATE FUNCTION dna_reject_probability_mutation() RETURNS trigger AS $dna$
            BEGIN
                RAISE EXCEPTION 'probability proof records are immutable';
            END;
            $dna$ LANGUAGE plpgsql
        """)
        for table in ("probability_forecasts", "probability_outcomes"):
            op.execute(
                f"CREATE TRIGGER dna_{table}_immutable BEFORE UPDATE OR DELETE ON {table} "
                "FOR EACH ROW EXECUTE FUNCTION dna_reject_probability_mutation()"
            )


def downgrade() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        for table in ("probability_forecasts", "probability_outcomes"):
            op.execute(f"DROP TRIGGER IF EXISTS dna_{table}_no_update")
            op.execute(f"DROP TRIGGER IF EXISTS dna_{table}_no_delete")
    elif dialect == "postgresql":
        for table in ("probability_forecasts", "probability_outcomes"):
            op.execute(f"DROP TRIGGER IF EXISTS dna_{table}_immutable ON {table}")
        op.execute("DROP FUNCTION IF EXISTS dna_reject_probability_mutation()")
    op.drop_index("ix_probability_outcome_source", table_name="probability_outcomes")
    op.drop_table("probability_outcomes")
    op.drop_index("ix_probability_subject", table_name="probability_forecasts")
    op.drop_index("ix_probability_scope", table_name="probability_forecasts")
    op.drop_table("probability_forecasts")
