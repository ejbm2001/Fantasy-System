"""Add quarantined public player identity candidates and append-only approvals."""
import sqlalchemy as sa
from alembic import op

revision = "0021_player_identity_candidates"
down_revision = "0020_feed_fetch_audits"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "player_identity_candidate_batches",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("source_url", sa.String(1000), nullable=False),
        sa.Column("source_revision", sa.String(160), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("dataset_sha256", sa.String(64), nullable=False, unique=True),
        sa.Column("records_received", sa.Integer(), nullable=False),
    )
    op.create_table(
        "player_identity_candidates",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("batch_id", sa.String(36), sa.ForeignKey(
            "player_identity_candidate_batches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("gsis_id", sa.String(160), nullable=False),
        sa.Column("canonical_player_id", sa.String(160)),
        sa.Column("provider", sa.String(80), nullable=False),
        sa.Column("provider_player_id", sa.String(160), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("reason", sa.String(240), nullable=False),
        sa.UniqueConstraint("batch_id", "provider", "provider_player_id", "gsis_id",
                            name="uq_identity_candidate_row"),
    )
    op.create_index("ix_identity_candidate_status", "player_identity_candidates",
                    ["status", "provider"])
    op.create_table(
        "player_identity_candidate_approvals",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("candidate_id", sa.String(36), sa.ForeignKey(
            "player_identity_candidates.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("approved_by", sa.String(160), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
    )
    dialect = op.get_bind().dialect.name
    for table in ("player_identity_candidate_batches", "player_identity_candidates",
                  "player_identity_candidate_approvals"):
        if dialect == "sqlite":
            op.execute(f"CREATE TRIGGER dna_{table}_no_update BEFORE UPDATE ON {table} BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END")
            op.execute(f"CREATE TRIGGER dna_{table}_no_delete BEFORE DELETE ON {table} BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END")
        elif dialect == "postgresql":
            fn = f"dna_reject_{table}_mutation"
            op.execute(f"CREATE FUNCTION {fn}() RETURNS trigger AS $dna$ BEGIN RAISE EXCEPTION '{table} is append-only'; END; $dna$ LANGUAGE plpgsql")
            op.execute(f"CREATE TRIGGER dna_{table}_immutable BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION {fn}()")


def downgrade():
    dialect = op.get_bind().dialect.name
    for table in ("player_identity_candidate_batches", "player_identity_candidates",
                  "player_identity_candidate_approvals"):
        if dialect == "sqlite":
            op.execute(f"DROP TRIGGER IF EXISTS dna_{table}_no_update")
            op.execute(f"DROP TRIGGER IF EXISTS dna_{table}_no_delete")
        elif dialect == "postgresql":
            op.execute(f"DROP TRIGGER IF EXISTS dna_{table}_immutable ON {table}")
            op.execute(f"DROP FUNCTION IF EXISTS dna_reject_{table}_mutation()")
    op.drop_table("player_identity_candidate_approvals")
    op.drop_index("ix_identity_candidate_status", table_name="player_identity_candidates")
    op.drop_table("player_identity_candidates")
    op.drop_table("player_identity_candidate_batches")
