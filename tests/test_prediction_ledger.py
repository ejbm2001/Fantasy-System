from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.predictions import PredictionRow
from app.services.prediction_ledger import record_prediction


def test_prediction_ledger_records_digest_and_rejects_mutation():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    now = datetime(2026, 12, 22, 12, tzinfo=UTC)
    with Session(engine) as session:
        row = record_prediction(
            session, owner_id="tenant-a", prediction_key="week16-player1",
            league_id="131831", season=2026, week=16, season_type="REG",
            subject_type="player", subject_id="player-1", position="QB",
            prediction_type="projection", scoring_format="ppr", predicted_value=21.5,
            confidence=0.7, model_version="fixture-v1",
            evidence_snapshot={"provider": "fixture", "verified": True},
            issued_at=now, lock_at=now + timedelta(hours=1),
            kickoff_at=now + timedelta(hours=1),
        )
        assert len(row.prediction_digest) == 64
        session.commit()
        row.predicted_value = 99
        with pytest.raises(ValueError, match="append-only"):
            session.flush()
    engine.dispose()


def test_prediction_ledger_rejects_naive_timestamps_and_bad_confidence():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    now = datetime(2026, 12, 22, 12, tzinfo=UTC)
    with Session(engine) as session:
        with pytest.raises(ValueError, match="timezone-aware"):
            record_prediction(
                session, owner_id="tenant-a", prediction_key="bad",
                league_id="131831", season=2026, week=16, season_type="REG",
                subject_type="player", subject_id="player-1", position="QB",
                prediction_type="projection", scoring_format="ppr", predicted_value=21.5,
                confidence=0.7, model_version="fixture-v1",
                evidence_snapshot={"provider": "fixture"},
                issued_at=now.replace(tzinfo=None), lock_at=now + timedelta(hours=1),
                kickoff_at=now + timedelta(hours=1),
            )
        with pytest.raises(ValueError, match="confidence"):
            record_prediction(
                session, owner_id="tenant-a", prediction_key="bad2",
                league_id="131831", season=2026, week=16, season_type="REG",
                subject_type="player", subject_id="player-1", position="QB",
                prediction_type="projection", scoring_format="ppr", predicted_value=21.5,
                confidence=1.5, model_version="fixture-v1",
                evidence_snapshot={"provider": "fixture"},
                issued_at=now, lock_at=now + timedelta(hours=1),
                kickoff_at=now + timedelta(hours=1),
            )
    engine.dispose()
