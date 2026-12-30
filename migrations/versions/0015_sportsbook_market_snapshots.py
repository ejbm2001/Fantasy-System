"""Add immutable source-attributed sportsbook market snapshots."""

import sqlalchemy as sa
from alembic import op

revision = "0015_sportsbook_market"
down_revision = "0014_flaim_yahoo_snapshot"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sportsbook_market_snapshots",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("game_id", sa.String(160), nullable=False),
        sa.Column("season", sa.Integer()),
        sa.Column("week", sa.Integer()),
        sa.Column("home_team", sa.String(3), nullable=False),
        sa.Column("away_team", sa.String(3), nullable=False),
        sa.Column("provider", sa.String(80), nullable=False),
        sa.Column("sportsbook", sa.String(120), nullable=False),
        sa.Column("source_record_id", sa.String(200), nullable=False),
        sa.Column("phase", sa.String(12), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kickoff_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("snapshot_sha256", sa.String(64), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("provider", "source_record_id", name="uq_sportsbook_source_record"),
    )
    op.create_index(
        "ix_sportsbook_game_phase",
        "sportsbook_market_snapshots",
        ["game_id", "phase", "retrieved_at"],
    )
    op.create_index(
        "ix_sportsbook_kickoff",
        "sportsbook_market_snapshots",
        ["kickoff_at", "game_id"],
    )
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        op.execute(
            "CREATE TRIGGER dna_sportsbook_market_snapshots_no_update "
            "BEFORE UPDATE ON sportsbook_market_snapshots "
            "BEGIN SELECT RAISE(ABORT, 'sportsbook market snapshots are append-only'); END"
        )
        op.execute(
            "CREATE TRIGGER dna_sportsbook_market_snapshots_no_delete "
            "BEFORE DELETE ON sportsbook_market_snapshots "
            "BEGIN SELECT RAISE(ABORT, 'sportsbook market snapshots are append-only'); END"
        )
    elif dialect == "postgresql":
        op.execute("""
            CREATE FUNCTION dna_reject_sportsbook_market_mutation() RETURNS trigger AS $dna$
            BEGIN
                RAISE EXCEPTION 'sportsbook market snapshots are append-only';
            END;
            $dna$ LANGUAGE plpgsql
        """)
        op.execute(
            "CREATE TRIGGER dna_sportsbook_market_snapshots_immutable "
            "BEFORE UPDATE OR DELETE ON sportsbook_market_snapshots "
            "FOR EACH ROW EXECUTE FUNCTION dna_reject_sportsbook_market_mutation()"
        )


def downgrade() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS dna_sportsbook_market_snapshots_no_update")
        op.execute("DROP TRIGGER IF EXISTS dna_sportsbook_market_snapshots_no_delete")
    elif dialect == "postgresql":
        op.execute(
            "DROP TRIGGER IF EXISTS dna_sportsbook_market_snapshots_immutable "
            "ON sportsbook_market_snapshots"
        )
        op.execute("DROP FUNCTION IF EXISTS dna_reject_sportsbook_market_mutation()")
    op.drop_index("ix_sportsbook_kickoff", table_name="sportsbook_market_snapshots")
    op.drop_index("ix_sportsbook_game_phase", table_name="sportsbook_market_snapshots")
    op.drop_table("sportsbook_market_snapshots")
