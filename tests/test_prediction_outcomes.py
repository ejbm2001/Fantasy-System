from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.predictions import PredictionRow
from app.services.prediction_outcomes import record_prediction_outcome


def _prediction(session: Session, owner_id: str = "tenant-a") -> PredictionRow:
    issued = datetime(2026, 12, 20, 12, tzinfo=UTC)
    row = PredictionRow(
        owner_id=owner_id, prediction_key="p-1", league_id="131831", season=2026,
        week=16, season_type="REG", subject_type="player", subject_id="p1",
        position="QB", prediction_type="projection", scoring_format="ppr",
        predicted_value=20.0, confidence=0.7, model_version="fixture-v1",
        evidence_snapshot={"source": "fixture", "state": "verified"},
        prediction_digest="b" * 64, issued_at=issued, lock_at=issued + timedelta(hours=1),
        kickoff_at=issued + timedelta(hours=2),
    )
    session.add(row)
    session.flush()
    return row


def test_outcome_is_captured_for_authenticated_owner():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        prediction = _prediction(session)
        retrieved = prediction.kickoff_at + timedelta(hours=4)
        outcome = record_prediction_outcome(
            session, owner_id="tenant-a", prediction_id=prediction.id,
            actual_value=24.3, actual_source="official_boxscore",
            source_record_id="game-123-player-p1", retrieved_at=retrieved,
            scored_at=retrieved + timedelta(seconds=1),
        )
        assert outcome.prediction_id == prediction.id
        assert outcome.actual_value == 24.3
    engine.dispose()


def test_outcome_rejects_cross_tenant_and_pre_kickoff_capture():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        prediction = _prediction(session)
        after = prediction.kickoff_at + timedelta(hours=1)
        with pytest.raises(LookupError, match="not found"):
            record_prediction_outcome(
                session, owner_id="tenant-b", prediction_id=prediction.id,
                actual_value=20, actual_source="boxscore", source_record_id="r1",
                retrieved_at=after, scored_at=after,
            )
        before = prediction.kickoff_at - timedelta(seconds=1)
        with pytest.raises(ValueError, match="before the event kickoff"):
            record_prediction_outcome(
                session, owner_id="tenant-a", prediction_id=prediction.id,
                actual_value=20, actual_source="boxscore", source_record_id="r1",
                retrieved_at=before, scored_at=after,
            )
    engine.dispose()


def test_outcome_rejects_nonfinite_values_and_nonmonotonic_times():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        prediction = _prediction(session)
        after = prediction.kickoff_at + timedelta(hours=1)
        with pytest.raises(ValueError, match="finite"):
            record_prediction_outcome(
                session, owner_id="tenant-a", prediction_id=prediction.id,
                actual_value=float("nan"), actual_source="boxscore", source_record_id="r1",
                retrieved_at=after, scored_at=after,
            )
        with pytest.raises(ValueError, match="cannot precede"):
            record_prediction_outcome(
                session, owner_id="tenant-a", prediction_id=prediction.id,
                actual_value=20, actual_source="boxscore", source_record_id="r1",
                retrieved_at=after, scored_at=after - timedelta(seconds=1),
            )
    engine.dispose()


def test_outcome_is_one_per_prediction():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        prediction = _prediction(session)
        after = prediction.kickoff_at + timedelta(hours=1)
        kwargs = dict(
            owner_id="tenant-a", prediction_id=prediction.id, actual_value=20,
            actual_source="boxscore", source_record_id="r1",
            retrieved_at=after, scored_at=after,
        )
        record_prediction_outcome(session, **kwargs)
        with pytest.raises(IntegrityError):
            record_prediction_outcome(session, **kwargs)
    engine.dispose()
