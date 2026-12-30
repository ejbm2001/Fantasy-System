"""Add explicit approved feed URL allowlist to source registry."""
import sqlalchemy as sa
from alembic import op

revision = "0019_source_registry_feed_urls"
down_revision = "0018_forecast_adjudication"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "source_registry",
        sa.Column("feed_urls", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    )


def downgrade():
    op.drop_column("source_registry", "feed_urls")
