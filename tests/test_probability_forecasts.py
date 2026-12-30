from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base import Base
from app.services.probability_forecasts import (
    probability_calibration_report,
    record_probability_forecast,
    record_probability_outcome,
)

ISSUED = datetime(2026, 12, 1, 12, tzinfo=UTC)
LOCK = datetime(2026, 12, 6, 12, tzinfo=UTC)
CUTOFF = datetime(2026, 12, 6, 16, tzinfo=UTC)
RETRIEVED = datetime(2026, 12, 6, 17, tzinfo=UTC)


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
    engine.dispose()


def add_forecast(session, *, key="f1", owner="tenant-a", event="matchup_win",
                 probability=0.72, league="league-a", model="dna-win-v1"):
    return record_probability_forecast(
        session,
        owner_id=owner,
        forecast_key=key,
        league_id=league,
        season=2026,
        week=14,
        season_type="REG",
        event_type=event,
        event_definition_version="v1",
        event_description="BRUNO BOYS finishes with more league-scored points than opponent",
        subject_type="fantasy_team",
        subject_id="team-8",
        probability=probability,
        model_version=model,
        evidence_snapshot={"league_truth_hash": "a" * 64, "scenario_set": "s1"},
        issued_at=ISSUED,
        lock_at=LOCK,
        event_cutoff_at=CUTOFF,
    )


def add_outcome(session, forecast, *, actual=True, source_id="official-matchup-14"):
    return record_probability_outcome(
        session,
        owner_id=forecast.owner_id,
        forecast_id=forecast.id,
        actual_outcome=actual,
        actual_source="yahoo_final_matchup",
        source_record_id=source_id,
        finality_policy="provider_final_v1",
        retrieved_at=RETRIEVED,
        scored_at=RETRIEVED + timedelta(minutes=2),
    )


def test_binary_probability_forecast_and_outcome_calibrate(session):
    forecast = add_forecast(session, probability=0.8)
    add_outcome(session, forecast, actual=True)
    report = probability_calibration_report(
        session, owner_id="tenant-a", event_type="matchup_win",
        as_of=datetime(2026, 12, 17, 12, tzinfo=UTC),
    )
    assert report["forecast_count"] == 1
    assert report["resolved_count"] == 1
    assert report["binary_metrics"]["count"] == 1
    assert report["binary_metrics"]["brier_score"] == 0.04
    assert report["binary_metrics"]["log_loss"] is not None
    assert report["calibration_status"] == "diagnostic_only"
    assert report["source"] == "durable_probability_forecast_ledger"
    assert report["by_model_version"]["dna-win-v1"]["count"] == 1
    assert report["by_model_version"]["dna-win-v1"]["brier_score"] == 0.04
    assert report["outcome_provenance"][0]["source_record_id"] == "official-matchup-14"
    assert report["outcome_provenance"][0]["finality_policy"] == "provider_final_v1"


def test_report_is_tenant_isolated_and_keeps_unresolved_forecasts(session):
    add_forecast(session, key="owned", probability=0.7)
    add_forecast(session, key="other", owner="tenant-b", probability=0.99)
    report = probability_calibration_report(
        session, owner_id="tenant-a", event_type="matchup_win",
        as_of=datetime(2026, 12, 17, 12, tzinfo=UTC),
    )
    assert report["forecast_count"] == 1
    assert report["resolved_count"] == 0
    assert len(report["unresolved_forecast_ids"]) == 1
    assert report["binary_metrics"]["brier_score"] is None


def test_report_filters_event_league_week_and_model(session):
    add_forecast(session, key="matchup", event="matchup_win", league="league-a", model="dna-a")
    add_forecast(session, key="threshold", event="player_threshold", league="league-a", model="dna-a")
    add_forecast(session, key="other-league", event="matchup_win", league="league-b", model="dna-b")
    report = probability_calibration_report(
        session, owner_id="tenant-a", event_type="matchup_win",
        league_id="league-a", season=2026, week=14, model_version="dna-a",
        as_of=datetime(2026, 12, 17, 12, tzinfo=UTC),
    )
    assert report["forecast_count"] == 1


@pytest.mark.parametrize("probability", [-0.01, 1.01, float("nan"), float("inf"), float("-inf")])
def test_rejects_invalid_probability(session, probability):
    with pytest.raises(ValueError, match="probability"):
        add_forecast(session, probability=probability)


def test_rejects_naive_timestamps_and_invalid_event_window(session):
    with pytest.raises(ValueError, match="timezone"):
        add_forecast(session)
        record_probability_forecast(
            session, owner_id="tenant-a", forecast_key="naive",
            event_type="matchup_win", event_definition_version="v1",
            event_description="Team wins", subject_type="team", subject_id="t1",
            probability=0.5, model_version="m1", evidence_snapshot={},
            issued_at=datetime(2026, 12, 1, 12), lock_at=LOCK, event_cutoff_at=CUTOFF,
        )
    with pytest.raises(ValueError, match="before lock"):
        record_probability_forecast(
            session, owner_id="tenant-a", forecast_key="late",
            event_type="matchup_win", event_definition_version="v1",
            event_description="Team wins", subject_type="team", subject_id="t1",
            probability=0.5, model_version="m1", evidence_snapshot={},
            issued_at=LOCK, lock_at=LOCK, event_cutoff_at=CUTOFF,
        )


def test_outcome_requires_finality_provenance_and_after_event_cutoff(session):
    forecast = add_forecast(session)
    with pytest.raises(ValueError, match="this tenant"):
        record_probability_outcome(
            session, owner_id="tenant-b", forecast_id=forecast.id,
            actual_outcome=True, actual_source="feed", source_record_id="cross-tenant",
            finality_policy="final-v1", retrieved_at=RETRIEVED, scored_at=RETRIEVED,
        )
    with pytest.raises(ValueError, match="before event cutoff"):
        record_probability_outcome(
            session, owner_id="tenant-a", forecast_id=forecast.id, actual_outcome=True,
            actual_source="feed", source_record_id="early",
            finality_policy="final-v1", retrieved_at=LOCK, scored_at=RETRIEVED,
        )
    with pytest.raises(ValueError, match="finality policy"):
        record_probability_outcome(
            session, owner_id="tenant-a", forecast_id=forecast.id, actual_outcome=True,
            actual_source="", source_record_id="no-source",
            finality_policy="", retrieved_at=RETRIEVED, scored_at=RETRIEVED,
        )


def test_outcomes_are_unique_and_boolean_only(session):
    forecast = add_forecast(session)
    with pytest.raises(ValueError, match="boolean"):
        add_outcome(session, forecast, actual=1)
    add_outcome(session, forecast)
    with pytest.raises(ValueError, match="immutable outcome"):
        add_outcome(session, forecast, source_id="duplicate")


def test_unique_source_record_cannot_be_reused(session):
    first = add_forecast(session, key="first")
    second = add_forecast(session, key="second")
    add_outcome(session, first, source_id="same-provider-record")
    with pytest.raises(IntegrityError):
        add_outcome(session, second, source_id="same-provider-record")
