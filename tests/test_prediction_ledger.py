from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.predictions import PredictionOutcomeRow
from app.services.prediction_ledger import (
    prediction_digest,
    projection_accuracy,
    record_outcome,
    record_prediction,
)


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
    engine.dispose()


def prediction_kwargs(**overrides):
    values = {
        "owner_id": "tenant-a",
        "prediction_key": "week-14-player-123-projection-v1",
        "league_id": "league-a",
        "season": 2026,
        "week": 14,
        "subject_type": "player",
        "subject_id": "player-123",
        "position": "RB",
        "prediction_type": "projection",
        "predicted_value": 17.5,
        "confidence": 0.8,
        "model_version": "dna-test-1",
        "evidence_snapshot": {"usage": "verified", "retrieved_at": "2026-12-01T12:00:00Z"},
        "issued_at": datetime(2026, 12, 1, 12, tzinfo=UTC),
        "lock_at": datetime(2026, 12, 6, 13, tzinfo=UTC),
        "kickoff_at": datetime(2026, 12, 6, 13, 5, tzinfo=UTC),
    }
    values.update(overrides)
    return values


def test_prediction_is_captured_before_kickoff_with_digest(session):
    row = record_prediction(session, **prediction_kwargs())
    assert row.predicted_value == 17.5
    assert len(row.prediction_digest) == 64
    assert row.issued_at < row.kickoff_at


def test_prediction_after_kickoff_is_rejected(session):
    with pytest.raises(ValueError, match="before kickoff"):
        record_prediction(
            session,
            **prediction_kwargs(
                issued_at=datetime(2026, 12, 6, 13, 6, tzinfo=UTC),
                lock_at=datetime(2026, 12, 6, 13, 6, tzinfo=UTC),
            ),
        )


def test_prediction_requires_timezone_aware_timestamps(session):
    with pytest.raises(ValueError, match="timezone"):
        record_prediction(
            session,
            **prediction_kwargs(issued_at=datetime(2026, 12, 1, 12)),
        )


def test_prediction_confidence_must_be_bounded(session):
    with pytest.raises(ValueError, match="between 0 and 1"):
        record_prediction(session, **prediction_kwargs(confidence=1.1))


def test_outcome_is_separate_and_can_only_be_recorded_once(session):
    row = record_prediction(session, **prediction_kwargs())
    outcome_args = {
        "owner_id": "tenant-a",
        "prediction_id": row.id,
        "actual_value": 21.0,
        "actual_source": "official-box-score",
        "source_record_id": "game-2026-week14-player123",
        "retrieved_at": datetime(2026, 12, 6, 17, tzinfo=UTC),
        "scored_at": datetime(2026, 12, 6, 17, 5, tzinfo=UTC),
    }
    outcome = record_outcome(session, **outcome_args)
    assert outcome.actual_value == 21.0
    assert row.predicted_value == 17.5
    with pytest.raises(ValueError, match="already has an outcome"):
        record_outcome(session, **outcome_args)
    assert session.query(PredictionOutcomeRow).count() == 1


def test_prediction_outcome_is_scoped_to_owning_tenant(session):
    row = record_prediction(session, **prediction_kwargs(owner_id="tenant-b"))
    with pytest.raises(ValueError, match="prediction does not exist"):
        record_outcome(
            session,
            owner_id="tenant-a",
            prediction_id=row.id,
            actual_value=19.0,
            actual_source="official-box-score",
            source_record_id="foreign-tenant-record",
            retrieved_at=datetime(2026, 12, 6, 17, tzinfo=UTC),
            scored_at=datetime(2026, 12, 6, 17, 5, tzinfo=UTC),
        )
    assert session.query(PredictionOutcomeRow).count() == 0


def test_outcome_cannot_precede_kickoff(session):
    row = record_prediction(session, **prediction_kwargs())
    with pytest.raises(ValueError, match="before kickoff"):
        record_outcome(
            session,
            owner_id="tenant-a",
            prediction_id=row.id,
            actual_value=10,
            actual_source="test",
            source_record_id="test-record",
            retrieved_at=datetime(2026, 12, 6, 13, tzinfo=UTC),
            scored_at=datetime(2026, 12, 6, 13, 1, tzinfo=UTC),
        )


def test_projection_metrics_are_correct_and_empty_is_not_zero_accuracy():
    metrics = projection_accuracy([(10, 12), (20, 17)])
    assert metrics["count"] == 2
    assert metrics["mae"] == pytest.approx(2.5)
    assert metrics["rmse"] == pytest.approx((6.5) ** 0.5)
    assert projection_accuracy([]) == {"count": 0, "mae": None, "rmse": None}


def test_digest_is_stable_across_mapping_order():
    assert prediction_digest({"a": 1, "b": 2}) == prediction_digest({"b": 2, "a": 1})


def test_prediction_must_not_have_non_finite_values(session):
    with pytest.raises(ValueError, match="finite"):
        record_prediction(session, **prediction_kwargs(predicted_value=float("nan")))
