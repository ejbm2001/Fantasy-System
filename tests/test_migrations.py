import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_migrations_upgrade_and_downgrade(tmp_path, monkeypatch):
    database_path = tmp_path / "migration-test.db"
    database_url = f"sqlite:///{database_path}"
    monkeypatch.setenv("DATABASE_URL", database_url)

    from app.core.config import get_settings

    get_settings.cache_clear()
    config = Config("alembic.ini")
    command.upgrade(config, "head")

    engine = create_engine(database_url)
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert {
        "alembic_version",
        "evidence_records",
        "player_identity_crosswalk",
        "evidence_conflicts",
        "source_registry",
        "nfl_players",
        "league_profiles",
        "league_roster_players",
        "oauth_states",
        "prediction_records",
        "prediction_outcomes",
        "start_sit_decisions",
        "start_sit_decision_outcomes",
        "waiver_decisions",
        "waiver_decision_outcomes",
        "probability_forecasts",
        "probability_outcomes",
        "yahoo_team_roster_snapshots",
        "yahoo_team_roster_snapshot_players",
        "flaim_yahoo_league_snapshots",
        "nfl_teams",
        "source_claims",
        "source_claim_relations",
        "source_forecast_evaluations",
        "forecast_adjudication_events",
    }.issubset(tables)
    evidence_indexes = {index["name"]: index for index in inspector.get_indexes("evidence_records")}
    assert bool(evidence_indexes["uq_evidence_provider_record_scope"]["unique"])
    assert evidence_indexes["uq_evidence_provider_record_scope"]["column_names"] == [
        "provider",
        "provider_record_id",
        "entity_type",
        "entity_id",
        "category",
    ]

    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    with engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO prediction_records (
                    id, owner_id, prediction_key, season, week, subject_type,
                    subject_id, prediction_type, predicted_value, model_version,
                    evidence_snapshot, prediction_digest, issued_at, lock_at, kickoff_at
                ) VALUES (
                    'prediction-test', 'tenant-test', 'test-key', 2026, 14, 'player',
                    'player-test', 'projection', 12.5, 'test-model',
                    '{}', 'digest', '2026-12-01T12:00:00+00:00',
                    '2026-12-06T13:00:00+00:00', '2026-12-06T13:05:00+00:00'
                )
                """
            )
        )
        connection.execute(
            text("""
                INSERT INTO prediction_outcomes (
                    id, prediction_id, actual_value, actual_source, source_record_id,
                    retrieved_at, scored_at
                ) VALUES (
                    'outcome-test', 'prediction-test', 14.0, 'test-feed', 'test-record',
                    '2026-12-10T12:00:00+00:00', '2026-12-10T12:05:00+00:00'
                )
            """)
        )
        connection.execute(
            text(
                """
                INSERT INTO start_sit_decisions (
                    id, owner_id, decision_key, league_id, league_configuration_hash,
                    league_truth_verified, season, week, season_type, lineup_slot, scoring_format,
                    recommended_player_id, alternative_player_id, recommended_eligibility_verified,
                    alternative_eligibility_verified, recommended_projected_points,
                    alternative_projected_points, model_version,
                    roster_snapshot, evidence_snapshot, decision_digest, issued_at, lock_at,
                    recommended_kickoff_at, alternative_kickoff_at
                ) VALUES (
                    'start-sit-test', 'tenant-test', 'week14-flex', 'league-test',
                    'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',
                    1, 2026, 14, 'REG', 'FLEX', 'ppr', 'player-a', 'player-b', 1, 1,
                    15.0, 12.0, 'test-model',
                    '{}', '{}', 'digest', '2026-12-01T12:00:00+00:00',
                    '2026-12-06T13:00:00+00:00', '2026-12-06T13:05:00+00:00',
                    '2026-12-06T16:25:00+00:00'
                )
                """
            )
        )
        with pytest.raises(DBAPIError, match="immutable"):
            connection.execute(
                text(
                    "UPDATE prediction_records SET predicted_value = 999 "
                    "WHERE id = 'prediction-test'"
                )
            )
        with pytest.raises(DBAPIError, match="immutable"):
            connection.execute(
                text(
                    "UPDATE start_sit_decisions SET recommended_projected_points = 999 "
                    "WHERE id = 'start-sit-test'"
                )
            )
        connection.execute(
            text(
                """
                INSERT INTO waiver_decisions (
                    id, owner_id, decision_key, league_id, league_configuration_hash,
                    season, week, add_player_id, drop_player_id, move_intent,
                    short_term_weeks, model_version, add_projected_points,
                    drop_projected_points, roster_snapshot, evidence_snapshot,
                    decision_digest, issued_at, waiver_deadline_at
                ) VALUES (
                    'waiver-test', 'tenant-test', 'waiver-week14', 'league-test',
                    'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb',
                    2026, 14, 'player-add', 'player-drop', 'temporary', 2,
                    'test-model', 16.0, 7.0, '{}', '{}', 'digest',
                    '2026-12-01T12:00:00+00:00', '2026-12-02T12:00:00+00:00'
                )
                """
            )
        )
        with pytest.raises(DBAPIError, match="immutable"):
            connection.execute(
                text(
                    "UPDATE waiver_decisions SET add_projected_points = 999 "
                    "WHERE id = 'waiver-test'"
                )
            )
        with pytest.raises(DBAPIError, match="immutable"):
            connection.execute(text("DELETE FROM prediction_outcomes WHERE id = 'outcome-test'"))

        connection.execute(text("""INSERT INTO probability_forecasts (id, owner_id, forecast_key, season, week, season_type, event_type, event_definition_version, event_description, subject_type, subject_id, probability, model_version, evidence_snapshot, forecast_digest, issued_at, lock_at, event_cutoff_at) VALUES ('probability-test','tenant-test','probability-key',2026,14,'REG','matchup_win','v1','Team wins matchup','fantasy_team','team-test',0.72,'dna-win-v1','{}','probability-digest','2026-12-01T12:00:00+00:00','2026-12-06T12:00:00+00:00','2026-12-06T16:00:00+00:00')"""))
        connection.execute(text("""INSERT INTO probability_outcomes (id, forecast_id, actual_outcome, actual_source, source_record_id, finality_policy, retrieved_at, scored_at) VALUES ('probability-outcome-test','probability-test',1,'official-provider','matchup-final-14','final-v1','2026-12-06T17:00:00+00:00','2026-12-06T17:05:00+00:00')"""))
        with pytest.raises(DBAPIError, match='immutable'):
            connection.execute(text("UPDATE probability_forecasts SET probability=0.01 WHERE id='probability-test'"))
        with pytest.raises(DBAPIError, match='immutable'):
            connection.execute(text("DELETE FROM probability_outcomes WHERE id='probability-outcome-test'"))

        connection.execute(text("""
            INSERT INTO flaim_yahoo_league_snapshots (
                id, owner_id, provider, provider_league_id, provider_team_id, season,
                bridge_source, source_authority, verification_state, retrieved_at,
                snapshot_sha256, snapshot, created_at
            ) VALUES (
                'flaim-snapshot-test', 'tenant-test', 'yahoo', '131831', '8', 2026,
                'flaim_connected_yahoo', 'connected_provider_read_unverified_by_dna',
                'imported_unverified', '2026-12-18T11:00:00+00:00',
                'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',
                '{}', '2026-12-18T11:00:00+00:00'
            )
        """))
        with pytest.raises(DBAPIError):
            connection.execute(text(
                "UPDATE flaim_yahoo_league_snapshots SET verification_state='verified' "
                "WHERE id='flaim-snapshot-test'"
            ))
        with pytest.raises(DBAPIError):
            connection.execute(text(
                "DELETE FROM flaim_yahoo_league_snapshots WHERE id='flaim-snapshot-test'"
            ))

        connection.execute(text("""
            INSERT INTO source_registry (
                id, provider_key, display_name, source_type, supported_categories,
                authority_notes, enabled, created_at
            ) VALUES (
                'claim-source-test', 'claim-test', 'Claim Test', 'publisher',
                '["team_news"]', '', 0, '2026-12-18T11:00:00+00:00'
            )
        """))
        connection.execute(text("""
            INSERT INTO source_claims (
                id, fingerprint, source_key, publisher_name, publisher_url, author_name,
                subject_type, subject_id, claim_type, evidence_class, claim_text,
                published_at, captured_at, metadata_json, created_at
            ) VALUES (
                'claim-test-row', 'cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc',
                'claim-test', 'Claim Test', 'https://example.com/story', 'Reporter',
                'team', 'nfl_team:kc', 'depth_chart', 'reported_fact', 'Test claim',
                '2026-12-18T10:00:00+00:00', '2026-12-18T11:00:00+00:00',
                '{}', '2026-12-18T11:00:00+00:00'
            )
        """))
        with pytest.raises(DBAPIError, match="append-only"):
            connection.execute(text("UPDATE source_claims SET claim_text='changed' WHERE id='claim-test-row'"))
        with pytest.raises(DBAPIError, match="append-only"):
            connection.execute(text("DELETE FROM source_claims WHERE id='claim-test-row'"))
        connection.execute(text("""INSERT INTO source_forecast_evaluations (id, claim_id, source_key, publisher_name, author_name, category, horizon_bucket, forecast_probability, baseline_probability, actual_outcome, outcome_definition_version, target_at, resolved_at, recorded_at) VALUES ('source-evaluation-test','claim-test-row','claim-test','Claim Test','Reporter','team_news','2-7d',0.75,0.60,1,'test-v1','2026-12-20T10:00:00+00:00','2026-12-20T11:00:00+00:00','2026-12-20T11:00:00+00:00')"""))
        with pytest.raises(DBAPIError, match="append-only"):
            connection.execute(text("UPDATE source_forecast_evaluations SET actual_outcome=0 WHERE id='source-evaluation-test'"))
        with pytest.raises(DBAPIError, match="append-only"):
            connection.execute(text("DELETE FROM source_forecast_evaluations WHERE id='source-evaluation-test'"))
        connection.execute(text("""INSERT INTO forecast_adjudication_events (id, claim_id, evaluation_id, status, actual_outcome, outcome_definition_version, reason, evidence_urls, reviewer, recorded_at) VALUES ('adjudication-test','claim-test-row','source-evaluation-test','disputed',NULL,NULL,'Conflicting evidence','["https://example.com/correction"]','reviewer','2026-12-21T12:00:00+00:00')"""))
        with pytest.raises(DBAPIError, match="append-only"):
            connection.execute(text("UPDATE forecast_adjudication_events SET status='resolved' WHERE id='adjudication-test'"))
        with pytest.raises(DBAPIError, match="append-only"):
            connection.execute(text("DELETE FROM forecast_adjudication_events WHERE id='adjudication-test'"))

    command.downgrade(config, "base")
    remaining = set(inspect(engine).get_table_names())
    assert "evidence_records" not in remaining
    assert "league_profiles" not in remaining
    assert "oauth_states" not in remaining
    assert "prediction_records" not in remaining
    assert "prediction_outcomes" not in remaining
    assert "start_sit_decisions" not in remaining
    assert "start_sit_decision_outcomes" not in remaining
    assert "waiver_decisions" not in remaining
    assert "waiver_decision_outcomes" not in remaining
    assert "probability_forecasts" not in remaining
    assert "probability_outcomes" not in remaining
    assert "yahoo_team_roster_snapshots" not in remaining
    assert "yahoo_team_roster_snapshot_players" not in remaining
    assert "flaim_yahoo_league_snapshots" not in remaining
    assert "nfl_teams" not in remaining
    assert "source_claims" not in remaining
    assert "source_claim_relations" not in remaining
    assert "source_forecast_evaluations" not in remaining
    assert "forecast_adjudication_events" not in remaining
    engine.dispose()
    get_settings.cache_clear()


def test_idempotency_migration_refuses_preexisting_duplicate_keys(tmp_path, monkeypatch):
    database_path = tmp_path / "duplicate-evidence.db"
    database_url = f"sqlite:///{database_path}"
    monkeypatch.setenv("DATABASE_URL", database_url)

    from datetime import UTC, datetime

    import pytest
    from sqlalchemy import text

    from app.core.config import get_settings

    get_settings.cache_clear()
    config = Config("alembic.ini")
    command.upgrade(config, "0002_players_sources_leagues")
    engine = create_engine(database_url)
    now = datetime.now(UTC).isoformat()
    with engine.begin() as connection:
        for row_id in ("duplicate-a", "duplicate-b"):
            connection.execute(
                text(
                    """
                    INSERT INTO evidence_records (
                        id, entity_type, entity_id, category, value, provider,
                        provider_record_id, state, retrieved_at, created_at
                    ) VALUES (
                        :id, 'player', 'player:1', 'injury', 'questionable',
                        'feed', 'same-provider-record', 'verified', :now, :now
                    )
                    """
                ),
                {"id": row_id, "now": now},
            )

    with pytest.raises(RuntimeError, match="duplicate provider-record identity"):
        command.upgrade(config, "head")

    assert "uq_evidence_provider_record_scope" not in {
        index["name"] for index in inspect(engine).get_indexes("evidence_records")
    }
    engine.dispose()
    get_settings.cache_clear()
