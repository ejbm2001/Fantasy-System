"""Persist week-scoped Yahoo roster assignments without inferring lock state."""

import sqlalchemy as sa
from alembic import op

revision = "0013_yahoo_roster_week_slots"
down_revision = "0012_yahoo_team_roster_snapshots"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "yahoo_team_roster_snapshots",
        sa.Column("week", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "yahoo_team_roster_snapshot_players",
        sa.Column("selected_position", sa.String(16), nullable=True),
    )
    op.add_column(
        "yahoo_team_roster_snapshot_players",
        sa.Column(
            "lineup_slot_state",
            sa.String(24),
            nullable=False,
            server_default="unknown",
        ),
    )
    op.add_column(
        "yahoo_team_roster_snapshot_players",
        sa.Column("lock_state", sa.String(24), nullable=False, server_default="unknown"),
    )


def downgrade() -> None:
    op.drop_column("yahoo_team_roster_snapshot_players", "lock_state")
    op.drop_column("yahoo_team_roster_snapshot_players", "lineup_slot_state")
    op.drop_column("yahoo_team_roster_snapshot_players", "selected_position")
    op.drop_column("yahoo_team_roster_snapshots", "week")
