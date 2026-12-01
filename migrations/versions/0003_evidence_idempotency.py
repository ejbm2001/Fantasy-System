"""Enforce scoped provider-record idempotency for evidence rows.

Existing duplicate identities are not silently removed. The migration aborts with
a clear error so operators can review and reconcile data before retrying.
"""

from alembic import op
import sqlalchemy as sa

revision = "0003_evidence_idempotency"
down_revision = "0002_players_sources_leagues"
branch_labels = None
depends_on = None

INDEX_NAME = "uq_evidence_provider_record_scope"
INDEX_COLUMNS = [
    "provider",
    "provider_record_id",
    "entity_type",
    "entity_id",
    "category",
]


def upgrade() -> None:
    connection = op.get_bind()
    duplicate = connection.execute(
        sa.text(
            """
            SELECT provider, provider_record_id, entity_type, entity_id, category, COUNT(*) AS n
            FROM evidence_records
            GROUP BY provider, provider_record_id, entity_type, entity_id, category
            HAVING COUNT(*) > 1
            LIMIT 1
            """
        )
    ).first()
    if duplicate is not None:
        raise RuntimeError(
            "Cannot enable evidence idempotency: duplicate provider-record identity exists "
            f"for provider={duplicate[0]!r}, record={duplicate[1]!r}, "
            f"entity={duplicate[2]}:{duplicate[3]}, category={duplicate[4]!r}. "
            "Reconcile duplicates explicitly, then rerun this migration."
        )
    op.create_index(INDEX_NAME, "evidence_records", INDEX_COLUMNS, unique=True)


def downgrade() -> None:
    op.drop_index(INDEX_NAME, table_name="evidence_records")
