"""Create immutable prediction snapshots and separately stored outcomes."""

import sqlalchemy as sa
from alembic import op

revision = "0006_prediction_proof"
down_revision = "0005_oauth_token_vault"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "prediction_records",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(160), nullable=False),
        sa.Column("prediction_key", sa.String(200), nullable=False),
        sa.Column("league_id", sa.String(160)),
        sa.Column("season", sa.Integer(), nullable=False),
        sa.Column("week", sa.Integer(), nullable=False),
        sa.Column("season_type", sa.String(8), nullable=False, server_default="REG"),
        sa.Column("subject_type", sa.String(24), nullable=False),
        sa.Column("subject_id", sa.String(160), nullable=False),
        sa.Column("position", sa.String(8)),
        sa.Column("prediction_type", sa.String(32), nullable=False),
        sa.Column("scoring_format", sa.String(40)),
        sa.Column("predicted_value", sa.Float(), nullable=False),
        sa.Column("confidence", sa.Float()),
        sa.Column("model_version", sa.String(80), nullable=False),
        sa.Column("evidence_snapshot", sa.JSON(), nullable=False),
        sa.Column("prediction_digest", sa.String(64), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lock_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kickoff_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("owner_id", "prediction_key", name="uq_prediction_owner_key"),
    )
    op.create_index(
        "ix_prediction_scope",
        "prediction_records",
        ["owner_id", "season", "week", "prediction_type"],
    )
    op.create_index(
        "ix_prediction_subject",
        "prediction_records",
        ["subject_type", "subject_id", "season", "week"],
    )
    op.create_table(
        "prediction_outcomes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "prediction_id",
            sa.String(36),
            sa.ForeignKey("prediction_records.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("actual_value", sa.Float(), nullable=False),
        sa.Column("actual_source", sa.String(120), nullable=False),
        sa.Column("source_record_id", sa.String(200), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scored_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("prediction_id", name="uq_prediction_outcome_once"),
    )
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        for table in ("prediction_records", "prediction_outcomes"):
            op.execute(
                f"CREATE TRIGGER dna_{table}_no_update BEFORE UPDATE ON {table} "
                "BEGIN SELECT RAISE(ABORT, 'prediction proof records are immutable'); END"
            )
            op.execute(
                f"CREATE TRIGGER dna_{table}_no_delete BEFORE DELETE ON {table} "
                "BEGIN SELECT RAISE(ABORT, 'prediction proof records are immutable'); END"
            )
    elif dialect == "postgresql":
        op.execute(
            """
            CREATE FUNCTION dna_reject_prediction_proof_mutation() RETURNS trigger AS $dna$
            BEGIN
                RAISE EXCEPTION 'prediction proof records are immutable';
            END;
            $dna$ LANGUAGE plpgsql
            """
        )
        for table in ("prediction_records", "prediction_outcomes"):
            op.execute(
                f"CREATE TRIGGER dna_{table}_immutable BEFORE UPDATE OR DELETE ON {table} "
                "FOR EACH ROW EXECUTE FUNCTION dna_reject_prediction_proof_mutation()"
            )

    op.create_index(
        "ix_prediction_outcome_source",
        "prediction_outcomes",
        ["actual_source", "retrieved_at"],
    )


def downgrade() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        for table in ("prediction_records", "prediction_outcomes"):
            op.execute(f"DROP TRIGGER IF EXISTS dna_{table}_no_update")
            op.execute(f"DROP TRIGGER IF EXISTS dna_{table}_no_delete")
    elif dialect == "postgresql":
        for table in ("prediction_records", "prediction_outcomes"):
            op.execute(f"DROP TRIGGER IF EXISTS dna_{table}_immutable ON {table}")
        op.execute("DROP FUNCTION IF EXISTS dna_reject_prediction_proof_mutation()")
    op.drop_index("ix_prediction_outcome_source", table_name="prediction_outcomes")
    op.drop_table("prediction_outcomes")
    op.drop_index("ix_prediction_subject", table_name="prediction_records")
    op.drop_index("ix_prediction_scope", table_name="prediction_records")
    op.drop_table("prediction_records")
