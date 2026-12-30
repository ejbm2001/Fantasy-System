"""Add source registry, canonical NFL player master and tenant-scoped leagues."""

import sqlalchemy as sa
from alembic import op

revision = "0002_players_sources_leagues"
down_revision = "0001_integrity_tables"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "source_registry",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("provider_key", sa.String(80), nullable=False, unique=True),
        sa.Column("display_name", sa.String(160), nullable=False),
        sa.Column("source_type", sa.String(40), nullable=False),
        sa.Column("supported_categories", sa.JSON(), nullable=False),
        sa.Column("authority_notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "nfl_players",
        sa.Column("canonical_player_id", sa.String(160), primary_key=True),
        sa.Column("full_name", sa.String(160), nullable=False),
        sa.Column("position", sa.String(8), nullable=False),
        sa.Column("current_team", sa.String(8)),
        sa.Column("roster_status", sa.String(32), nullable=False, server_default="unknown"),
        sa.Column("source_provider", sa.String(80), nullable=False),
        sa.Column("source_record_id", sa.String(160), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_nfl_players_team_position", "nfl_players", ["current_team", "position"])
    op.create_table(
        "league_profiles",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(160), nullable=False),
        sa.Column("provider", sa.String(40), nullable=False),
        sa.Column("provider_user_id", sa.String(160), nullable=False),
        sa.Column("provider_league_id", sa.String(160), nullable=False),
        sa.Column("provider_team_id", sa.String(160)),
        sa.Column("season", sa.Integer(), nullable=False),
        sa.Column("configuration", sa.JSON(), nullable=False),
        sa.Column("configuration_hash", sa.String(64), nullable=False),
        sa.Column("verification_state", sa.String(20), nullable=False, server_default="unknown"),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "owner_id",
            "provider",
            "provider_league_id",
            "season",
            name="uq_owner_provider_league",
        ),
    )
    op.create_index("ix_league_owner_provider", "league_profiles", ["owner_id", "provider"])


def downgrade() -> None:
    op.drop_index("ix_league_owner_provider", table_name="league_profiles")
    op.drop_table("league_profiles")
    op.drop_index("ix_nfl_players_team_position", table_name="nfl_players")
    op.drop_table("nfl_players")
    op.drop_table("source_registry")
