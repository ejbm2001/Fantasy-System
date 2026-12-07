"""Persist authenticated, league-scoped roster eligibility snapshots."""

import sqlalchemy as sa
from alembic import op

revision = "0010_league_roster_eligibility"
down_revision = "0009_oauth_nonce_pkce"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "league_roster_players",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("owner_id", sa.String(length=160), nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("provider_user_id", sa.String(length=160), nullable=False),
        sa.Column("provider_league_id", sa.String(length=160), nullable=False),
        sa.Column("season", sa.Integer(), nullable=False),
        sa.Column("canonical_player_id", sa.String(length=160), nullable=False),
        sa.Column("position", sa.String(length=8), nullable=False),
        sa.Column("eligible_positions", sa.JSON(), nullable=False),
        sa.Column("verification_state", sa.String(length=24), nullable=False),
        sa.Column("source_provider", sa.String(length=80), nullable=False),
        sa.Column("source_record_id", sa.String(length=160), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "owner_id",
            "provider",
            "provider_league_id",
            "season",
            "canonical_player_id",
            name="uq_league_roster_player",
        ),
    )
    op.create_index(
        "ix_league_roster_scope",
        "league_roster_players",
        ["owner_id", "provider", "provider_league_id", "season"],
    )


def downgrade() -> None:
    op.drop_index("ix_league_roster_scope", table_name="league_roster_players")
    op.drop_table("league_roster_players")
