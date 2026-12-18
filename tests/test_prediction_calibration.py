from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.predictions import PredictionOutcomeRow, PredictionRow
from app.services.prediction_calibration import prediction_calibration_report


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
    engine.dispose()


def add_pair(
    session,
    *,
    prediction_id,
    owner="tenant-a",
    league="league-a",
    scoring="ppr",
    prediction_type="projection",
    model="dna-v1",
    position="RB",
    season=2026,
    week=14,
    predicted=18.0,
    actual=14.0,
):
    prediction = PredictionRow(
        id=prediction_id,
        owner_id=owner,
        prediction_key=f"key-{prediction_id}",
        league_id=league,
        season=season,
        week=week,
        season_type="REG",
        subject_type="player",
        subject_id=f"player-{prediction_id}",
        position=position,
        prediction_type=prediction_type,
        scoring_format=scoring,
        predicted_value=predicted,
        confidence=0.85,
        model_version=model,
        evidence_snapshot={"source": "test"},
        prediction_digest="a" * 64,
        issued_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
        lock_at=datetime(2026, 12, 6, 12, tzinfo=UTC),
        kickoff_at=datetime(2026, 12, 6, 13, tzinfo=UTC),
    )
    session.add(prediction)
    session.flush()
    session.add(
        PredictionOutcomeRow(
            id=f"outcome-{prediction_id}",
            prediction_id=prediction_id,
            actual_value=actual,
            actual_source="official-box-score",
            source_record_id=f"game-record-{prediction_id}",
            retrieved_at=datetime(2026, 12, 6, 17, tzinfo=UTC),
            scored_at=datetime(2026, 12, 6, 17, 5, tzinfo=UTC),
        )
    )
    session.flush()
    return prediction


def test_report_uses_only_authenticated_tenant_persisted_ppr_projections(session):
    add_pair(session, prediction_id="a1", predicted=18.0, actual=14.0)
    add_pair(session, prediction_id="b1", owner="tenant-b", predicted=100.0, actual=0.0)
    add_pair(session, prediction_id="rank1", prediction_type="ranking")
    add_pair(session, prediction_id="std1", scoring="standard")

    report = prediction_calibration_report(
        session,
        owner_id="tenant-a",
        season=2026,
        as_of=datetime(2026, 12, 17, 20, tzinfo=UTC),
    )

    assert report["forecast_count"] == 1
    assert report["resolved_count"] == 1
    assert report["numeric_metrics"]["mae"] == 4.0
    assert report["numeric_metrics"]["mean_error"] == 4.0
    assert report["source"] == "durable_prediction_ledger"
    assert report["calibration_status"] == "diagnostic_only"
    assert report["probability_calibration_status"] == (
        "not_available_no_stored_event_probabilities"
    )
    assert report["by_model_version"]["dna-v1"]["count"] == 1


def test_report_filters_by_week_league_position_and_model_version(session):
    add_pair(session, prediction_id="a1", week=14, league="league-a", model="dna-v1")
    add_pair(session, prediction_id="a2", week=15, league="league-a", model="dna-v2")
    add_pair(session, prediction_id="a3", week=14, league="league-b", model="dna-v1")
    add_pair(session, prediction_id="a4", week=14, league="league-a", position="WR")

    report = prediction_calibration_report(
        session,
        owner_id="tenant-a",
        season=2026,
        week=14,
        league_id="league-a",
        position="RB",
        model_version="dna-v1",
        as_of=datetime(2026, 12, 17, 20, tzinfo=UTC),
    )

    assert report["forecast_count"] == 1
    assert list(report["by_model_version"]) == ["dna-v1"]


def test_report_is_empty_not_zero_error_when_no_outcomes_exist(session):
    prediction = PredictionRow(
        id="unresolved",
        owner_id="tenant-a",
        prediction_key="unresolved-key",
        league_id="league-a",
        season=2026,
        week=14,
        season_type="REG",
        subject_type="player",
        subject_id="player-1",
        position="RB",
        prediction_type="projection",
        scoring_format="ppr",
        predicted_value=18.0,
        confidence=0.8,
        model_version="dna-v1",
        evidence_snapshot={},
        prediction_digest="b" * 64,
        issued_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
        lock_at=datetime(2026, 12, 6, 12, tzinfo=UTC),
        kickoff_at=datetime(2026, 12, 6, 13, tzinfo=UTC),
    )
    session.add(prediction)
    session.flush()

    report = prediction_calibration_report(
        session,
        owner_id="tenant-a",
        season=2026,
        as_of=datetime(2026, 12, 17, 20, tzinfo=UTC),
    )

    assert report["forecast_count"] == 1
    assert report["resolved_count"] == 0
    assert report["numeric_metrics"]["mae"] is None
    assert report["unresolved_forecast_ids"] == ["unresolved"]


def test_report_requires_timezone_aware_as_of(session):
    with pytest.raises(ValueError, match="timezone"):
        prediction_calibration_report(
            session,
            owner_id="tenant-a",
            season=2026,
            as_of=datetime(2026, 12, 17, 20),
        )


def test_report_requires_valid_season_type(session):
    with pytest.raises(ValueError, match="season_type"):
        prediction_calibration_report(
            session,
            owner_id="tenant-a",
            season=2026,
            season_type="PRE",
        )
