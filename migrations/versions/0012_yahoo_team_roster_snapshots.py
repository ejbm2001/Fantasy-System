"""Add append-only, team-aware Yahoo roster snapshots."""

import sqlalchemy as sa
from alembic import op

revision = "0012_yahoo_team_roster_snapshots"
down_revision = "0011_probability_forecasts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "yahoo_team_roster_snapshots",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(160), nullable=False),
        sa.Column("provider", sa.String(40), nullable=False),
        sa.Column("provider_user_id", sa.String(160), nullable=False),
        sa.Column("provider_league_id", sa.String(160), nullable=False),
        sa.Column("season", sa.Integer(), nullable=False),
        sa.Column("provider_team_id", sa.String(160), nullable=False),
        sa.Column("provider_team_key", sa.String(200), nullable=False),
        sa.Column("source_provider", sa.String(80), nullable=False),
        sa.Column("source_record_id", sa.String(200), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completeness_state", sa.String(24), nullable=False),
        sa.Column("player_count", sa.Integer(), nullable=False),
    )
    op.create_index(
        "ix_yahoo_team_roster_scope",
        "yahoo_team_roster_snapshots",
        [
            "owner_id",
            "provider",
            "provider_league_id",
            "season",
            "provider_team_id",
            "retrieved_at",
        ],
    )
    op.create_table(
        "yahoo_team_roster_snapshot_players",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "snapshot_id",
            sa.String(36),
            sa.ForeignKey("yahoo_team_roster_snapshots.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("provider_player_id", sa.String(160), nullable=False),
        sa.Column("canonical_player_id", sa.String(160), nullable=False),
        sa.Column("position", sa.String(8), nullable=False),
        sa.Column("eligible_positions", sa.JSON(), nullable=False),
        sa.Column("eligibility_state", sa.String(32), nullable=False),
        sa.UniqueConstraint(
            "snapshot_id",
            "canonical_player_id",
            name="uq_yahoo_team_snapshot_player",
        ),
    )
    op.create_index(
        "ix_yahoo_team_snapshot_player_identity",
        "yahoo_team_roster_snapshot_players",
        ["canonical_player_id"],
    )

    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        for table in (
            "yahoo_team_roster_snapshots",
            "yahoo_team_roster_snapshot_players",
        ):
            op.execute(
                f"CREATE TRIGGER dna_{table}_no_update BEFORE UPDATE ON {table} "
                "BEGIN SELECT RAISE(ABORT, 'Yahoo roster snapshots are append-only'); END"
            )
            op.execute(
                f"CREATE TRIGGER dna_{table}_no_delete BEFORE DELETE ON {table} "
                "BEGIN SELECT RAISE(ABORT, 'Yahoo roster snapshots are append-only'); END"
            )
    elif dialect == "postgresql":
        op.execute("""
            CREATE FUNCTION dna_reject_yahoo_roster_snapshot_mutation() RETURNS trigger AS $dna$
            BEGIN
                RAISE EXCEPTION 'Yahoo roster snapshots are append-only';
            END;
            $dna$ LANGUAGE plpgsql
        """)
        for table in (
            "yahoo_team_roster_snapshots",
            "yahoo_team_roster_snapshot_players",
        ):
            op.execute(
                f"CREATE TRIGGER dna_{table}_immutable BEFORE UPDATE OR DELETE ON {table} "
                "FOR EACH ROW EXECUTE FUNCTION dna_reject_yahoo_roster_snapshot_mutation()"
            )


def downgrade() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        for table in (
            "yahoo_team_roster_snapshots",
            "yahoo_team_roster_snapshot_players",
        ):
            op.execute(f"DROP TRIGGER IF EXISTS dna_{table}_no_update")
            op.execute(f"DROP TRIGGER IF EXISTS dna_{table}_no_delete")
    elif dialect == "postgresql":
        for table in (
            "yahoo_team_roster_snapshots",
            "yahoo_team_roster_snapshot_players",
        ):
            op.execute(f"DROP TRIGGER IF EXISTS dna_{table}_immutable ON {table}")
        op.execute("DROP FUNCTION IF EXISTS dna_reject_yahoo_roster_snapshot_mutation()")

    op.drop_index(
        "ix_yahoo_team_snapshot_player_identity",
        table_name="yahoo_team_roster_snapshot_players",
    )
    op.drop_table("yahoo_team_roster_snapshot_players")
    op.drop_index("ix_yahoo_team_roster_scope", table_name="yahoo_team_roster_snapshots")
    op.drop_table("yahoo_team_roster_snapshots")
