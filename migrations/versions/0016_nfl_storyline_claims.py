"""Add NFL team registry and immutable source claim ledger."""
import sqlalchemy as sa
from alembic import op
revision="0016_nfl_storyline_claims"
down_revision="0015_sportsbook_market_snapshots"
branch_labels=None
depends_on=None

def _install(table,function_name):
    dialect=op.get_bind().dialect.name
    if dialect=="sqlite":
        op.execute(f"CREATE TRIGGER dna_{table}_no_update BEFORE UPDATE ON {table} BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END")
        op.execute(f"CREATE TRIGGER dna_{table}_no_delete BEFORE DELETE ON {table} BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END")
    elif dialect=="postgresql":
        op.execute(f"CREATE FUNCTION {function_name}() RETURNS trigger AS $dna$ BEGIN RAISE EXCEPTION '{table} is append-only'; END; $dna$ LANGUAGE plpgsql")
        op.execute(f"CREATE TRIGGER dna_{table}_immutable BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION {function_name}()")

def _drop(table,function_name):
    dialect=op.get_bind().dialect.name
    if dialect=="sqlite":
        op.execute(f"DROP TRIGGER IF EXISTS dna_{table}_no_update"); op.execute(f"DROP TRIGGER IF EXISTS dna_{table}_no_delete")
    elif dialect=="postgresql":
        op.execute(f"DROP TRIGGER IF EXISTS dna_{table}_immutable ON {table}"); op.execute(f"DROP FUNCTION IF EXISTS {function_name}()")

def upgrade():
    op.create_table("nfl_teams",
        sa.Column("team_id",sa.String(40),primary_key=True),sa.Column("abbreviation",sa.String(8),nullable=False,unique=True),
        sa.Column("full_name",sa.String(120),nullable=False),sa.Column("conference",sa.String(8),nullable=False),
        sa.Column("division",sa.String(8),nullable=False),sa.Column("aliases",sa.JSON(),nullable=False),
        sa.Column("active",sa.Boolean(),nullable=False),sa.Column("updated_at",sa.DateTime(timezone=True),nullable=False))
    op.create_table("source_claims",
        sa.Column("id",sa.String(36),primary_key=True),sa.Column("fingerprint",sa.String(64),nullable=False,unique=True),
        sa.Column("source_key",sa.String(80),sa.ForeignKey("source_registry.provider_key",ondelete="RESTRICT"),nullable=False),
        sa.Column("publisher_name",sa.String(160),nullable=False),sa.Column("publisher_url",sa.String(1000),nullable=False),
        sa.Column("author_name",sa.String(160)),sa.Column("subject_type",sa.String(40),nullable=False),
        sa.Column("subject_id",sa.String(160),nullable=False),sa.Column("claim_type",sa.String(80),nullable=False),
        sa.Column("evidence_class",sa.String(32),nullable=False),sa.Column("claim_text",sa.Text(),nullable=False),
        sa.Column("published_at",sa.DateTime(timezone=True),nullable=False),sa.Column("captured_at",sa.DateTime(timezone=True),nullable=False),
        sa.Column("effective_at",sa.DateTime(timezone=True)),sa.Column("forecast_probability",sa.Float()),
        sa.Column("independence_cluster_id",sa.String(160)),
        sa.Column("correction_of_id",sa.String(36),sa.ForeignKey("source_claims.id",ondelete="RESTRICT")),
        sa.Column("metadata_json",sa.JSON(),nullable=False),sa.Column("created_at",sa.DateTime(timezone=True),nullable=False))
    op.create_index("ix_source_claim_subject_time","source_claims",["subject_type","subject_id","published_at"])
    op.create_index("ix_source_claim_source_time","source_claims",["source_key","published_at"])
    op.create_index("ix_source_claim_class_type","source_claims",["evidence_class","claim_type"])
    op.create_table("source_claim_relations",
        sa.Column("id",sa.String(36),primary_key=True),sa.Column("claim_id",sa.String(36),sa.ForeignKey("source_claims.id",ondelete="RESTRICT"),nullable=False),
        sa.Column("related_claim_id",sa.String(36),sa.ForeignKey("source_claims.id",ondelete="RESTRICT"),nullable=False),
        sa.Column("relation_type",sa.String(24),nullable=False),sa.Column("created_at",sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint("claim_id","related_claim_id","relation_type",name="uq_source_claim_relation"))
    op.create_index("ix_source_claim_relation_related","source_claim_relations",["related_claim_id"])
    _install("source_claims","dna_reject_source_claim_mutation")
    _install("source_claim_relations","dna_reject_source_claim_relation_mutation")

def downgrade():
    _drop("source_claim_relations","dna_reject_source_claim_relation_mutation")
    _drop("source_claims","dna_reject_source_claim_mutation")
    op.drop_index("ix_source_claim_relation_related",table_name="source_claim_relations")
    op.drop_table("source_claim_relations")
    op.drop_index("ix_source_claim_class_type",table_name="source_claims")
    op.drop_index("ix_source_claim_source_time",table_name="source_claims")
    op.drop_index("ix_source_claim_subject_time",table_name="source_claims")
    op.drop_table("source_claims")
    op.drop_table("nfl_teams")
