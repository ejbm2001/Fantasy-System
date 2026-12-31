from datetime import UTC, datetime

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import DBAPIError


def test_source_claim_and_fetch_audit_migrations_are_immutable(tmp_path, monkeypatch):
    database_url = f"sqlite:///{tmp_path / 'source-ledger.db'}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    from app.core.config import get_settings
    get_settings.cache_clear()

    command.upgrade(Config("alembic.ini"), "head")
    engine = create_engine(database_url)
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert {
        "nfl_teams",
        "source_claims",
        "source_claim_relations",
        "source_forecast_evaluations",
        "forecast_adjudication_events",
        "feed_fetch_audits",
        "source_governance",
        "source_governance_events",
    }.issubset(tables)
    assert "feed_urls" in {column["name"] for column in inspector.get_columns("source_registry")}
    assert "observed_at" in {column["name"] for column in inspector.get_columns("evidence_records")}
    governance_columns = {column["name"] for column in inspector.get_columns("source_governance")}
    assert {"trust_tier", "license_status", "timestamp_semantics", "freshness_seconds",
            "review_reference", "reviewed_at", "active"}.issubset(governance_columns)

    now = datetime.now(UTC).isoformat()
    with engine.begin() as connection:
        connection.execute(text("""
            INSERT INTO source_registry (
                id, provider_key, display_name, source_type, supported_categories,
                authority_notes, feed_urls, enabled, created_at
            ) VALUES (
                'source-1', 'official-example', 'Official Example', 'rss',
                '["injury"]', '', '[]', 1, :now
            )
        """), {"now": now})
        connection.execute(text("""
            INSERT INTO source_governance_events (
                id, provider_key, policy_version, action, policy_snapshot,
                reviewed_by, review_reference, recorded_at
            ) VALUES (
                'governance-event-1', 'official-example', 'v1', 'created', '{}',
                'operator-1', 'review-ref-1', :now
            )
        """), {"now": now})
        connection.execute(text("""
            INSERT INTO source_claims (
                id, fingerprint, source_key, publisher_name, publisher_url,
                subject_type, subject_id, claim_type, evidence_class, claim_text,
                published_at, captured_at, effective_at, forecast_probability,
                independence_cluster_id, correction_of_id, metadata_json, created_at
            ) VALUES (
                'claim-1', 'fingerprint-1', 'official-example', 'Official Example',
                'https://example.com/report', 'player', 'player-1', 'injury_status',
                'verified_fact', 'Player injury report', :now, :now, NULL, NULL,
                NULL, NULL, '{}', :now
            )
        """), {"now": now})
        with pytest.raises(DBAPIError, match="append-only"):
            connection.execute(text("UPDATE source_claims SET claim_text='rewritten' WHERE id='claim-1'"))
        with pytest.raises(DBAPIError, match="append-only"):
            connection.execute(text("DELETE FROM source_claims WHERE id='claim-1'"))
        with pytest.raises(DBAPIError, match="source governance history is immutable"):
            connection.execute(text("UPDATE source_governance_events SET policy_version='v2' WHERE id='governance-event-1'"))
        with pytest.raises(DBAPIError, match="source governance history is immutable"):
            connection.execute(text("DELETE FROM source_governance_events WHERE id='governance-event-1'"))
    engine.dispose()
    get_settings.cache_clear()
