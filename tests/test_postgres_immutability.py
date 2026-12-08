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

from app.services.start_sit_accuracy import record_start_sit_decision
from app.services.waiver_accuracy import record_waiver_decision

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
        ],
    )
    now = datetime.now(UTC)
    prediction_id = str(uuid4())
    start_sit_id = str(uuid4())
    waiver_id = str(uuid4())
    row_ids = {
        "prediction_records": prediction_id,
        "prediction_outcomes": str(uuid4()),
        "start_sit_decisions": start_sit_id,
        "start_sit_decision_outcomes": str(uuid4()),
        "waiver_decisions": waiver_id,
        "waiver_decision_outcomes": str(uuid4()),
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
        }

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


def _session_with_barrier_after_first_read(engine, barrier):
    session = Session(engine)
    original_scalar = session.scalar
    first_read = True

    def synchronized_scalar(statement, *args, **kwargs):
        nonlocal first_read
        result = original_scalar(statement, *args, **kwargs)
        if first_read:
            first_read = False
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
