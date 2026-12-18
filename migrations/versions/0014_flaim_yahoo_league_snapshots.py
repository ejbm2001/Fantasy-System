"""Add append-only tenant-scoped Flaim Yahoo league snapshots."""

import sqlalchemy as sa
from alembic import op

revision = "0014_flaim_yahoo_league_snapshots"
down_revision = "0013_yahoo_roster_week_slots"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "flaim_yahoo_league_snapshots",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(160), nullable=False),
        sa.Column("provider", sa.String(40), nullable=False),
        sa.Column("provider_league_id", sa.String(160), nullable=False),
        sa.Column("provider_team_id", sa.String(160), nullable=False),
        sa.Column("season", sa.Integer(), nullable=False),
        sa.Column("bridge_source", sa.String(80), nullable=False),
        sa.Column("source_authority", sa.String(100), nullable=False),
        sa.Column("verification_state", sa.String(24), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("snapshot_sha256", sa.String(64), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_flaim_yahoo_snapshot_scope",
        "flaim_yahoo_league_snapshots",
        ["owner_id", "provider_league_id", "season", "retrieved_at"],
    )
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        op.execute(
            "CREATE TRIGGER dna_flaim_yahoo_league_snapshots_no_update "
            "BEFORE UPDATE ON flaim_yahoo_league_snapshots "
            "BEGIN SELECT RAISE(ABORT, 'Flaim Yahoo snapshots are append-only'); END"
        )
        op.execute(
            "CREATE TRIGGER dna_flaim_yahoo_league_snapshots_no_delete "
            "BEFORE DELETE ON flaim_yahoo_league_snapshots "
            "BEGIN SELECT RAISE(ABORT, 'Flaim Yahoo snapshots are append-only'); END"
        )
    elif dialect == "postgresql":
        op.execute("""
            CREATE FUNCTION dna_reject_flaim_yahoo_snapshot_mutation() RETURNS trigger AS $dna$
            BEGIN
                RAISE EXCEPTION 'Flaim Yahoo snapshots are append-only';
            END;
            $dna$ LANGUAGE plpgsql
        """)
        op.execute(
            "CREATE TRIGGER dna_flaim_yahoo_league_snapshots_immutable "
            "BEFORE UPDATE OR DELETE ON flaim_yahoo_league_snapshots "
            "FOR EACH ROW EXECUTE FUNCTION dna_reject_flaim_yahoo_snapshot_mutation()"
        )


def downgrade() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS dna_flaim_yahoo_league_snapshots_no_update")
        op.execute("DROP TRIGGER IF EXISTS dna_flaim_yahoo_league_snapshots_no_delete")
    elif dialect == "postgresql":
        op.execute(
            "DROP TRIGGER IF EXISTS dna_flaim_yahoo_league_snapshots_immutable "
            "ON flaim_yahoo_league_snapshots"
        )
        op.execute("DROP FUNCTION IF EXISTS dna_reject_flaim_yahoo_snapshot_mutation()")
    op.drop_index("ix_flaim_yahoo_snapshot_scope", table_name="flaim_yahoo_league_snapshots")
    op.drop_table("flaim_yahoo_league_snapshots")
