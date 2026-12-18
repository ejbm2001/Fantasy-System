"""PostgreSQL-specific acceptance tests for immutable prediction proof tables."""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import MetaData, create_engine, delete, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.db.models import PlayerCrosswalkRow
from app.db.repositories import store_crosswalk, store_evidence
from app.integrations.nflverse_results import WeeklyPlayerResult
from app.services.integrity_firewall import EvidenceCategory, EvidenceRecord, EvidenceState
from app.services.start_sit_accuracy import (
    record_start_sit_decision,
    score_finalized_start_sit_decisions,
)
from app.services.waiver_accuracy import record_waiver_decision, record_waiver_outcome

DATABASE_URL = os.getenv("DNA_POSTGRES_TEST_URL")
pytestmark = pytest.mark.skipif(
    not DATABASE_URL,
    reason="requires the dedicated PostgreSQL acceptance database",
)


def test_postgres_migrations_install_working_immutability_triggers():
    engine = create_engine(DATABASE_URL)
    metadata = MetaData()
    metadata.reflect(
        bind=engine,
        only=[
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
            "source_claims",
            "source_claim_relations",
            "source_forecast_evaluations",
            "forecast_adjudication_events",
            "feed_fetch_audits",
        ],
    )
    now = datetime.now(UTC)
    prediction_id = str(uuid4())
    start_sit_id = str(uuid4())
    waiver_id = str(uuid4())
    probability_id = str(uuid4())
    yahoo_snapshot_id = str(uuid4())
    yahoo_snapshot_player_id = str(uuid4())
    flaim_snapshot_id = str(uuid4())
    row_ids = {
        "prediction_records": prediction_id,
        "prediction_outcomes": str(uuid4()),
        "start_sit_decisions": start_sit_id,
        "start_sit_decision_outcomes": str(uuid4()),
        "waiver_decisions": waiver_id,
        "waiver_decision_outcomes": str(uuid4()),
        "probability_forecasts": probability_id,
        "probability_outcomes": str(uuid4()),
        "yahoo_team_roster_snapshots": yahoo_snapshot_id,
        "yahoo_team_roster_snapshot_players": yahoo_snapshot_player_id,
        "flaim_yahoo_league_snapshots": flaim_snapshot_id,
    }

    with engine.begin() as connection:
        trigger_names = set(
            connection.scalars(
                text(
                    """
                    SELECT trg.tgname
                    FROM pg_trigger AS trg
                    JOIN pg_class AS tbl ON tbl.oid = trg.tgrelid
                    WHERE NOT trg.tgisinternal
                      AND trg.tgname LIKE 'dna_%_immutable'
                    """
                )
            ).all()
        )
        assert trigger_names == {
            "dna_prediction_records_immutable",
            "dna_prediction_outcomes_immutable",
            "dna_start_sit_decisions_immutable",
            "dna_start_sit_decision_outcomes_immutable",
            "dna_waiver_decisions_immutable",
            "dna_waiver_decision_outcomes_immutable",
            "dna_probability_forecasts_immutable",
            "dna_probability_outcomes_immutable",
            "dna_yahoo_team_roster_snapshots_immutable",
            "dna_yahoo_team_roster_snapshot_players_immutable",
            "dna_flaim_yahoo_league_snapshots_immutable",
            "dna_source_claims_immutable",
            "dna_source_claim_relations_immutable",
            "dna_source_forecast_evaluations_immutable",
            "dna_forecast_adjudication_immutable",
            "dna_feed_fetch_audits_immutable",
        }

        connection.execute(text("""
            INSERT INTO source_registry (
                id, provider_key, display_name, source_type, supported_categories,
                authority_notes, enabled, created_at
            ) VALUES (
                'scorecard-source-test', 'scorecard-test', 'Scorecard Test', 'publisher',
                '["team_news"]', '', TRUE, :now
            )
        """), {"now": now})
        connection.execute(text("""
            INSERT INTO source_claims (
                id, fingerprint, source_key, publisher_name, publisher_url, author_name,
                subject_type, subject_id, claim_type, evidence_class, claim_text,
                published_at, captured_at, forecast_probability, metadata_json, created_at
            ) VALUES (
                'scorecard-claim-test', 'dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd',
                'scorecard-test', 'Scorecard Test', 'https://example.com/score', 'Analyst',
                'team', 'nfl_team:kc', 'team_win', 'projection', 'Team will win',
                :now, :now, 0.72, '{"intake_category":"team_outcome"}', :now
            )
        """), {"now": now})
        connection.execute(text("""
            INSERT INTO source_forecast_evaluations (
                id, claim_id, source_key, publisher_name, author_name, category,
                horizon_bucket, forecast_probability, baseline_probability,
                actual_outcome, outcome_definition_version, target_at, resolved_at, recorded_at
            ) VALUES (
                'scorecard-evaluation-test', 'scorecard-claim-test', 'scorecard-test',
                'Scorecard Test', 'Analyst', 'team_outcome', '2-7d', 0.72, 0.55,
                TRUE, 'team-win-v1', :target, :resolved, :resolved
            )
        """), {"target": now + timedelta(days=2), "resolved": now + timedelta(days=2, hours=1)})
        with pytest.raises(DBAPIError, match="append-only"):
            with connection.begin_nested():
                connection.execute(text("UPDATE source_forecast_evaluations SET actual_outcome=FALSE WHERE id='scorecard-evaluation-test'"))
        with pytest.raises(DBAPIError, match="append-only"):
            with connection.begin_nested():
                connection.execute(text("DELETE FROM source_forecast_evaluations WHERE id='scorecard-evaluation-test'"))
        connection.execute(text("""
            INSERT INTO forecast_adjudication_events (
                id, claim_id, evaluation_id, status, actual_outcome, outcome_definition_version,
                reason, evidence_urls, reviewer, recorded_at
            ) VALUES (
                'scorecard-adjudication-test', 'scorecard-claim-test', 'scorecard-evaluation-test',
                'disputed', NULL, NULL, 'Conflicting evidence', '["https://example.com/correction"]',
                'reviewer', :now
            )
        """), {"now": now + timedelta(days=3)})
        with pytest.raises(DBAPIError, match="append-only"):
            with connection.begin_nested():
                connection.execute(text("UPDATE forecast_adjudication_events SET status='resolved' WHERE id='scorecard-adjudication-test'"))
        with pytest.raises(DBAPIError, match="append-only"):
            with connection.begin_nested():
                connection.execute(text("DELETE FROM forecast_adjudication_events WHERE id='scorecard-adjudication-test'"))

        connection.execute(
            metadata.tables["prediction_records"]
            .insert()
            .values(
                id=prediction_id,
                owner_id="postgres-test-owner",
                prediction_key=prediction_id,
                season=2026,
                week=14,
                season_type="REG",
                subject_type="player",
                subject_id="nfl:test-player",
                prediction_type="projection",
                scoring_format="ppr",
                predicted_value=12.5,
                model_version="postgres-test",
                evidence_snapshot={},
                prediction_digest="a" * 64,
                issued_at=now,
                lock_at=now + timedelta(hours=1),
                kickoff_at=now + timedelta(hours=2),
            )
        )
        connection.execute(
            metadata.tables["prediction_outcomes"]
            .insert()
            .values(
                id=row_ids["prediction_outcomes"],
                prediction_id=prediction_id,
                actual_value=10.0,
                actual_source="postgres-test",
                source_record_id="result-1",
                retrieved_at=now + timedelta(hours=3),
                scored_at=now + timedelta(hours=3),
            )
        )
        connection.execute(
            metadata.tables["start_sit_decisions"]
            .insert()
            .values(
                id=start_sit_id,
                owner_id="postgres-test-owner",
                decision_key=start_sit_id,
                league_id="test-league",
                league_configuration_hash="b" * 64,
                league_truth_verified=True,
                season=2026,
                week=14,
                season_type="REG",
                lineup_slot="FLEX",
                scoring_format="ppr",
                recommended_player_id="nfl:player-a",
                alternative_player_id="nfl:player-b",
                recommended_eligibility_verified=True,
                alternative_eligibility_verified=True,
                recommended_projected_points=14.0,
                alternative_projected_points=11.0,
                model_version="postgres-test",
                roster_snapshot={},
                evidence_snapshot={},
                decision_digest="c" * 64,
                issued_at=now,
                lock_at=now + timedelta(hours=1),
                recommended_kickoff_at=now + timedelta(hours=2),
                alternative_kickoff_at=now + timedelta(hours=3),
            )
        )
        connection.execute(
            metadata.tables["start_sit_decision_outcomes"]
            .insert()
            .values(
                id=row_ids["start_sit_decision_outcomes"],
                decision_id=start_sit_id,
                recommended_actual_points=13.0,
                alternative_actual_points=9.0,
                recommended_actual_source="postgres-test",
                alternative_actual_source="postgres-test",
                recommended_source_record_id="result-a",
                alternative_source_record_id="result-b",
                recommended_retrieved_at=now + timedelta(hours=4),
                alternative_retrieved_at=now + timedelta(hours=4),
                scored_at=now + timedelta(hours=4),
            )
        )
        connection.execute(
            metadata.tables["waiver_decisions"]
            .insert()
            .values(
                id=waiver_id,
                owner_id="postgres-test-owner",
                decision_key=waiver_id,
                league_id="test-league",
                league_configuration_hash="d" * 64,
                season=2026,
                week=14,
                add_player_id="nfl:add",
                drop_player_id="nfl:drop",
                move_intent="temporary",
                short_term_weeks=1,
                model_version="postgres-test",
                add_projected_points=8.0,
                drop_projected_points=5.0,
                roster_snapshot={},
                evidence_snapshot={},
                decision_digest="e" * 64,
                issued_at=now,
                waiver_deadline_at=now + timedelta(hours=1),
            )
        )
        connection.execute(
            metadata.tables["waiver_decision_outcomes"]
            .insert()
            .values(
                id=row_ids["waiver_decision_outcomes"],
                decision_id=waiver_id,
                acquisition_status="acquired",
                acquisition_source="postgres-test",
                acquisition_record_id="claim-1",
                horizon_weeks=1,
                retrieved_at=now + timedelta(days=7),
                scored_at=now + timedelta(days=7),
            )
        )

    with engine.begin() as connection:
        connection.execute(
            metadata.tables["probability_forecasts"].insert().values(
                id=probability_id,
                owner_id="postgres-test-owner",
                forecast_key=probability_id,
                league_id="test-league",
                season=2026,
                week=14,
                season_type="REG",
                event_type="matchup_win",
                event_definition_version="v1",
                event_description="Fantasy team wins its matchup",
                subject_type="fantasy_team",
                subject_id="team-test",
                probability=0.72,
                model_version="postgres-test",
                evidence_snapshot={},
                forecast_digest="f" * 64,
                issued_at=now,
                lock_at=now + timedelta(hours=1),
                event_cutoff_at=now + timedelta(hours=2),
            )
        )
        connection.execute(
            metadata.tables["probability_outcomes"].insert().values(
                id=row_ids["probability_outcomes"],
                forecast_id=probability_id,
                actual_outcome=True,
                actual_source="postgres-test",
                source_record_id="final-matchup-1",
                finality_policy="provider-final-v1",
                retrieved_at=now + timedelta(hours=3),
                scored_at=now + timedelta(hours=3),
            )
        )


        connection.execute(
            metadata.tables["yahoo_team_roster_snapshots"].insert().values(
                id=yahoo_snapshot_id,
                owner_id="postgres-test-owner",
                provider="yahoo",
                provider_user_id="yahoo-user",
                provider_league_id="131831",
                season=2026,
                provider_team_id="8",
                provider_team_key="470.l.131831.t.8",
                source_provider="yahoo",
                source_record_id=f"yahoo:roster:{yahoo_snapshot_id}",
                retrieved_at=now,
                completeness_state="provider_response_parsed",
                player_count=1,
            )
        )
        connection.execute(
            metadata.tables["yahoo_team_roster_snapshot_players"].insert().values(
                id=yahoo_snapshot_player_id,
                snapshot_id=yahoo_snapshot_id,
                provider_player_id="yahoo-player-1",
                canonical_player_id="nfl:postgres-player-1",
                position="WR",
                eligible_positions=["WR", "W/R/T"],
                eligibility_state="provider_observed_unverified",
            )
        )

        connection.execute(
            metadata.tables["flaim_yahoo_league_snapshots"].insert().values(
                id=flaim_snapshot_id,
                owner_id="postgres-test-owner",
                provider="yahoo",
                provider_league_id="131831",
                provider_team_id="8",
                season=2026,
                bridge_source="flaim_connected_yahoo",
                source_authority="connected_provider_read_unverified_by_dna",
                verification_state="imported_unverified",
                retrieved_at=now,
                snapshot_sha256="a" * 64,
                snapshot={"league_id": "131831"},
                created_at=now,
            )
        )

    for table_name, row_id in row_ids.items():
        table = metadata.tables[table_name]
        with engine.connect() as connection:
            transaction = connection.begin()
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(update(table).where(table.c.id == row_id).values(id=row_id))
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(delete(table).where(table.c.id == row_id))
            transaction.rollback()

    engine.dispose()


def test_postgres_unique_violation_rolls_back_and_connection_recovers():
    engine = create_engine(DATABASE_URL)
    metadata = MetaData()
    metadata.reflect(bind=engine, only=["prediction_records"])
    table = metadata.tables["prediction_records"]
    now = datetime.now(UTC)
    first = {
        "id": str(uuid4()),
        "owner_id": "postgres-rollback-owner",
        "prediction_key": "rollback-recovery-key",
        "season": 2026,
        "week": 14,
        "season_type": "REG",
        "subject_type": "player",
        "subject_id": "nfl:rollback-test-player",
        "prediction_type": "projection",
        "scoring_format": "ppr",
        "predicted_value": 12.5,
        "model_version": "postgres-rollback-test",
        "evidence_snapshot": {},
        "prediction_digest": "f" * 64,
        "issued_at": now,
        "lock_at": now + timedelta(hours=1),
        "kickoff_at": now + timedelta(hours=2),
    }
    duplicate = {**first, "id": str(uuid4())}

    with engine.connect() as connection:
        transaction = connection.begin()
        connection.execute(table.insert().values(**first))
        with pytest.raises(DBAPIError):
            connection.execute(table.insert().values(**duplicate))
        transaction.rollback()

        with connection.begin():
            count_after_rollback = connection.scalar(
                text(
                    "SELECT count(*) FROM prediction_records "
                    "WHERE owner_id = :owner AND prediction_key = :key"
                ),
                {"owner": first["owner_id"], "key": first["prediction_key"]},
            )
            assert count_after_rollback == 0

            connection.execute(table.insert().values(**first))
            count_after_recovery = connection.scalar(
                text(
                    "SELECT count(*) FROM prediction_records "
                    "WHERE owner_id = :owner AND prediction_key = :key"
                ),
                {"owner": first["owner_id"], "key": first["prediction_key"]},
            )
            assert count_after_recovery == 1

    engine.dispose()


def _session_with_barrier_after_first_read(engine, barrier, *, scalar_call=1):
    session = Session(engine)
    original_scalar = session.scalar
    scalar_calls = 0

    def synchronized_scalar(statement, *args, **kwargs):
        nonlocal scalar_calls
        result = original_scalar(statement, *args, **kwargs)
        scalar_calls += 1
        if scalar_calls == scalar_call:
            barrier.wait(timeout=10)
        return result

    session.scalar = synchronized_scalar
    return session


def test_postgres_concurrent_identical_start_sit_captures_return_one_decision():
    engine = create_engine(DATABASE_URL, pool_size=4)
    now = datetime.now(UTC)
    decision_key = f"concurrent-start-sit-{uuid4()}"
    barrier = Barrier(2)
    kwargs = {
        "owner_id": "postgres-concurrency-owner",
        "decision_key": decision_key,
        "league_id": "postgres-concurrency-league",
        "league_configuration_hash": "1" * 64,
        "league_truth_verified": True,
        "season": 2026,
        "week": 14,
        "lineup_slot": "FLEX",
        "scoring_format": "ppr",
        "recommended_player_id": "nfl:concurrent-player-a",
        "alternative_player_id": "nfl:concurrent-player-b",
        "recommended_projected_points": 16.5,
        "alternative_projected_points": 14.2,
        "recommended_eligibility_verified": True,
        "alternative_eligibility_verified": True,
        "model_version": "postgres-concurrency-test",
        "roster_snapshot": {
            "eligible_players": ["nfl:concurrent-player-a", "nfl:concurrent-player-b"]
        },
        "evidence_snapshot": {"availability": "verified"},
        "issued_at": now,
        "lock_at": now + timedelta(hours=1),
        "recommended_kickoff_at": now + timedelta(hours=2),
        "alternative_kickoff_at": now + timedelta(hours=3),
        "now": now,
    }

    def capture(_):
        with _session_with_barrier_after_first_read(engine, barrier) as session:
            try:
                decision = record_start_sit_decision(session, **kwargs)
                session.commit()
                return decision.id
            except Exception:
                session.rollback()
                raise

    with ThreadPoolExecutor(max_workers=2) as executor:
        decision_ids = list(executor.map(capture, range(2)))

    assert decision_ids[0] == decision_ids[1]
    with engine.connect() as connection:
        count = connection.scalar(
            text(
                "SELECT count(*) FROM start_sit_decisions "
                "WHERE owner_id = :owner AND decision_key = :key"
            ),
            {"owner": kwargs["owner_id"], "key": decision_key},
        )
    assert count == 1
    engine.dispose()


def test_postgres_concurrent_identical_waiver_captures_return_one_decision():
    engine = create_engine(DATABASE_URL, pool_size=4)
    now = datetime.now(UTC)
    decision_key = f"concurrent-waiver-{uuid4()}"
    barrier = Barrier(2)
    kwargs = {
        "owner_id": "postgres-concurrency-owner",
        "decision_key": decision_key,
        "league_id": "postgres-concurrency-league",
        "league_configuration_hash": "2" * 64,
        "season": 2026,
        "week": 14,
        "add_player_id": "nfl:concurrent-add",
        "drop_player_id": "nfl:concurrent-drop",
        "waiver_priority": 1,
        "move_intent": "temporary",
        "short_term_weeks": 2,
        "model_version": "postgres-concurrency-test",
        "add_projected_points": 15.5,
        "drop_projected_points": 8.0,
        "roster_snapshot": {"bench": ["nfl:concurrent-drop"]},
        "evidence_snapshot": {"role": "verified"},
        "issued_at": now,
        "waiver_deadline_at": now + timedelta(hours=1),
        "now": now,
    }

    def capture(_):
        with _session_with_barrier_after_first_read(engine, barrier) as session:
            try:
                decision = record_waiver_decision(session, **kwargs)
                session.commit()
                return decision.id
            except Exception:
                session.rollback()
                raise

    with ThreadPoolExecutor(max_workers=2) as executor:
        decision_ids = list(executor.map(capture, range(2)))

    assert decision_ids[0] == decision_ids[1]
    with engine.connect() as connection:
        count = connection.scalar(
            text(
                "SELECT count(*) FROM waiver_decisions "
                "WHERE owner_id = :owner AND decision_key = :key"
            ),
            {"owner": kwargs["owner_id"], "key": decision_key},
        )
    assert count == 1
    engine.dispose()


def test_postgres_concurrent_identical_waiver_outcomes_return_one_record():
    engine = create_engine(DATABASE_URL, pool_size=4)
    now = datetime(2026, 12, 1, 12, tzinfo=UTC)
    with Session(engine) as setup:
        decision = record_waiver_decision(
            setup,
            owner_id="postgres-outcome-owner",
            decision_key=f"concurrent-waiver-outcome-{uuid4()}",
            league_id="postgres-outcome-league",
            league_configuration_hash="3" * 64,
            season=2026,
            week=14,
            add_player_id="nfl:outcome-add",
            drop_player_id="nfl:outcome-drop",
            waiver_priority=1,
            move_intent="temporary",
            short_term_weeks=2,
            model_version="postgres-outcome-test",
            add_projected_points=15.5,
            drop_projected_points=8.0,
            roster_snapshot={"bench": ["nfl:outcome-drop"]},
            evidence_snapshot={"role": "verified"},
            issued_at=now,
            waiver_deadline_at=now + timedelta(days=1),
            now=now,
        )
        setup.commit()
        decision_id = decision.id

    barrier = Barrier(2)
    retrieved = datetime(2026, 12, 10, 12, tzinfo=UTC)
    kwargs = {
        "decision_id": decision_id,
        "acquisition_status": "acquired",
        "acquisition_source": "provider",
        "acquisition_record_id": "concurrent-claim-1",
        "horizon_weeks": 1,
        "add_actual_points": 22.0,
        "drop_actual_points": 7.0,
        "add_actual_source": "official-stats",
        "drop_actual_source": "official-stats",
        "add_source_record_id": "concurrent-added-week14",
        "drop_source_record_id": "concurrent-dropped-week14",
        "retrieved_at": retrieved,
        "scored_at": retrieved + timedelta(minutes=5),
    }

    def record(_):
        with _session_with_barrier_after_first_read(engine, barrier) as session:
            try:
                outcome = record_waiver_outcome(session, **kwargs)
                session.commit()
                return outcome.id
            except Exception:
                session.rollback()
                raise

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcome_ids = list(executor.map(record, range(2)))

    assert outcome_ids[0] == outcome_ids[1]
    with engine.connect() as connection:
        count = connection.scalar(
            text(
                "SELECT count(*) FROM waiver_decision_outcomes "
                "WHERE decision_id = :decision_id AND horizon_weeks = 1"
            ),
            {"decision_id": decision_id},
        )
    assert count == 1
    engine.dispose()


def test_postgres_concurrent_start_sit_scoring_records_one_outcome():
    engine = create_engine(DATABASE_URL, pool_size=4)
    now = datetime(2026, 12, 1, 12, tzinfo=UTC)
    with Session(engine) as setup:
        setup.add_all(
            [
                PlayerCrosswalkRow(
                    provider="nflverse",
                    provider_player_id=f"nflverse-a-{uuid4()}",
                    canonical_player_id="nfl:concurrent-score-a",
                ),
                PlayerCrosswalkRow(
                    provider="nflverse",
                    provider_player_id=f"nflverse-b-{uuid4()}",
                    canonical_player_id="nfl:concurrent-score-b",
                ),
            ]
        )
        crosswalks = {
            row.canonical_player_id: row.provider_player_id
            for row in setup.query(PlayerCrosswalkRow)
            .filter(
                PlayerCrosswalkRow.canonical_player_id.in_(
                    ["nfl:concurrent-score-a", "nfl:concurrent-score-b"]
                )
            )
            .all()
        }
        player_a = crosswalks["nfl:concurrent-score-a"]
        player_b = crosswalks["nfl:concurrent-score-b"]
        decision = record_start_sit_decision(
            setup,
            owner_id="postgres-outcome-owner",
            decision_key=f"concurrent-start-sit-score-{uuid4()}",
            league_id="postgres-outcome-league",
            league_configuration_hash="4" * 64,
            league_truth_verified=True,
            season=2026,
            week=14,
            lineup_slot="FLEX",
            scoring_format="ppr",
            recommended_player_id="nfl:concurrent-score-a",
            alternative_player_id="nfl:concurrent-score-b",
            recommended_projected_points=16.5,
            alternative_projected_points=14.2,
            recommended_eligibility_verified=True,
            alternative_eligibility_verified=True,
            model_version="postgres-outcome-test",
            roster_snapshot={
                "eligible_players": ["nfl:concurrent-score-a", "nfl:concurrent-score-b"]
            },
            evidence_snapshot={"availability": "verified"},
            issued_at=now,
            lock_at=now + timedelta(days=5),
            recommended_kickoff_at=now + timedelta(days=5, minutes=5),
            alternative_kickoff_at=now + timedelta(days=5, hours=3),
            now=now,
        )
        setup.commit()
        decision_id = decision.id

    results = [
        WeeklyPlayerResult(
            player_id=player_a,
            season=2026,
            week=14,
            fantasy_points_ppr=18.0,
            source="nflverse:stats_player_week",
            source_record_id=f"nflverse:2026:REG:14:{player_a}",
            retrieved_at=datetime(2026, 12, 10, 12, tzinfo=UTC),
        ),
        WeeklyPlayerResult(
            player_id=player_b,
            season=2026,
            week=14,
            fantasy_points_ppr=11.0,
            source="nflverse:stats_player_week",
            source_record_id=f"nflverse:2026:REG:14:{player_b}",
            retrieved_at=datetime(2026, 12, 10, 12, tzinfo=UTC),
        ),
    ]
    barrier = Barrier(2)

    def score(_):
        with _session_with_barrier_after_first_read(engine, barrier, scalar_call=2) as session:
            try:
                count = score_finalized_start_sit_decisions(
                    session,
                    results,
                    owner_id="postgres-outcome-owner",
                    confirmed_final=True,
                    scored_at=datetime(2026, 12, 10, 12, 5, tzinfo=UTC),
                )
                session.commit()
                return count
            except Exception:
                session.rollback()
                raise

    with ThreadPoolExecutor(max_workers=2) as executor:
        recorded_counts = list(executor.map(score, range(2)))

    assert sorted(recorded_counts) == [0, 1]
    with engine.connect() as connection:
        count = connection.scalar(
            text(
                "SELECT count(*) FROM start_sit_decision_outcomes WHERE decision_id = :decision_id"
            ),
            {"decision_id": decision_id},
        )
    assert count == 1
    engine.dispose()


def test_postgres_concurrent_identical_evidence_ingestion_returns_one_record():
    engine = create_engine(DATABASE_URL, pool_size=4)
    record = EvidenceRecord(
        entity_type="player",
        entity_id="nfl:concurrent-evidence-player",
        category=EvidenceCategory.INJURY,
        value="questionable",
        provider="postgres-concurrency-feed",
        provider_record_id=f"concurrent-evidence-{uuid4()}",
        state=EvidenceState.VERIFIED,
        retrieved_at=datetime.now(UTC),
        payload_sha256="5" * 64,
    )
    barrier = Barrier(2)

    def ingest(_):
        with _session_with_barrier_after_first_read(engine, barrier) as session:
            try:
                row = store_evidence(session, record)
                session.commit()
                return row.id
            except Exception:
                session.rollback()
                raise

    with ThreadPoolExecutor(max_workers=2) as executor:
        evidence_ids = list(executor.map(ingest, range(2)))

    assert evidence_ids[0] == evidence_ids[1]
    with engine.connect() as connection:
        count = connection.scalar(
            text(
                "SELECT count(*) FROM evidence_records "
                "WHERE provider = :provider AND provider_record_id = :record_id"
            ),
            {"provider": record.provider, "record_id": record.provider_record_id},
        )
    assert count == 1
    engine.dispose()


def test_postgres_concurrent_identical_player_crosswalks_return_one_record():
    engine = create_engine(DATABASE_URL, pool_size=4)
    provider_player_id = f"concurrent-player-{uuid4()}"
    canonical_player_id = f"nfl:{uuid4()}"
    barrier = Barrier(2)

    def map_player(_):
        with _session_with_barrier_after_first_read(engine, barrier) as session:
            try:
                row = store_crosswalk(
                    session,
                    provider="yahoo",
                    provider_player_id=provider_player_id,
                    canonical_player_id=canonical_player_id,
                )
                session.commit()
                return row.id
            except Exception:
                session.rollback()
                raise

    with ThreadPoolExecutor(max_workers=2) as executor:
        crosswalk_ids = list(executor.map(map_player, range(2)))

    assert crosswalk_ids[0] == crosswalk_ids[1]
    with engine.connect() as connection:
        count = connection.scalar(
            text(
                "SELECT count(*) FROM player_identity_crosswalk "
                "WHERE provider = 'yahoo' AND provider_player_id = :provider_player_id"
            ),
            {"provider_player_id": provider_player_id},
        )
    assert count == 1
    engine.dispose()
