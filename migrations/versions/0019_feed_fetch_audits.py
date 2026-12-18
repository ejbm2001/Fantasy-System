"""Add append-only audit records for approved NFL feed fetches."""
import sqlalchemy as sa
from alembic import op

revision = "0019_feed_fetch_audits"
down_revision = "0018_source_registry_feed_urls"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "feed_fetch_audits",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("source_key", sa.String(80), sa.ForeignKey("source_registry.provider_key", ondelete="RESTRICT"), nullable=False),
        sa.Column("feed_url", sa.String(1000), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("http_status", sa.Integer()),
        sa.Column("payload_sha256", sa.String(64)),
        sa.Column("item_count", sa.Integer(), nullable=False),
        sa.Column("skipped_count", sa.Integer(), nullable=False),
        sa.Column("error_code", sa.String(80)),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_feed_fetch_source_time", "feed_fetch_audits", ["source_key", "started_at"])
    op.create_index("ix_feed_fetch_status_time", "feed_fetch_audits", ["status", "started_at"])
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        op.execute("CREATE TRIGGER dna_feed_fetch_audits_no_update BEFORE UPDATE ON feed_fetch_audits BEGIN SELECT RAISE(ABORT, 'feed_fetch_audits is append-only'); END")
        op.execute("CREATE TRIGGER dna_feed_fetch_audits_no_delete BEFORE DELETE ON feed_fetch_audits BEGIN SELECT RAISE(ABORT, 'feed_fetch_audits is append-only'); END")
    elif dialect == "postgresql":
        op.execute("CREATE FUNCTION dna_reject_feed_fetch_audit_mutation() RETURNS trigger AS $dna$ BEGIN RAISE EXCEPTION 'feed_fetch_audits is append-only'; END; $dna$ LANGUAGE plpgsql")
        op.execute("CREATE TRIGGER dna_feed_fetch_audits_immutable BEFORE UPDATE OR DELETE ON feed_fetch_audits FOR EACH ROW EXECUTE FUNCTION dna_reject_feed_fetch_audit_mutation()")


def downgrade():
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS dna_feed_fetch_audits_no_update")
        op.execute("DROP TRIGGER IF EXISTS dna_feed_fetch_audits_no_delete")
    elif dialect == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS dna_feed_fetch_audits_immutable ON feed_fetch_audits")
        op.execute("DROP FUNCTION IF EXISTS dna_reject_feed_fetch_audit_mutation()")
    op.drop_index("ix_feed_fetch_status_time", table_name="feed_fetch_audits")
    op.drop_index("ix_feed_fetch_source_time", table_name="feed_fetch_audits")
    op.drop_table("feed_fetch_audits")
