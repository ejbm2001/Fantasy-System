from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.predictions import PredictionOutcomeRow, PredictionRow


def _prediction(owner_id: str, key: str) -> PredictionRow:
    now = datetime(2026, 12, 22, 12, tzinfo=UTC)
    return PredictionRow(
        owner_id=owner_id, prediction_key=key, league_id="131831", season=2026,
        week=16, season_type="REG", subject_type="player", subject_id="player-1",
        position="QB", prediction_type="projection", scoring_format="ppr",
        predicted_value=21.5, confidence=None, model_version="fixture-v1",
        evidence_snapshot={"source": "fixture", "verified": True},
        prediction_digest="a" * 64, issued_at=now, lock_at=now + timedelta(hours=1),
        kickoff_at=now + timedelta(hours=1),
    )


def test_prediction_keys_are_unique_per_tenant_not_globally():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([_prediction("tenant-a", "same-key"), _prediction("tenant-b", "same-key")])
        session.flush()
        assert session.query(PredictionRow).count() == 2
        session.add(_prediction("tenant-a", "same-key"))
        with pytest.raises(IntegrityError):
            session.flush()
    engine.dispose()


def test_prediction_outcome_is_one_to_one_and_references_prediction():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        prediction = _prediction("tenant-a", "week16-player1")
        session.add(prediction)
        session.flush()
        now = datetime(2026, 12, 22, 12, tzinfo=UTC)
        outcome = PredictionOutcomeRow(
            prediction_id=prediction.id, actual_value=19.2, actual_source="fixture",
            source_record_id="boxscore-1", retrieved_at=now, scored_at=now,
        )
        session.add(outcome)
        session.flush()
        assert session.query(PredictionOutcomeRow).filter_by(
            prediction_id=prediction.id
        ).one().actual_value == 19.2
    engine.dispose()
