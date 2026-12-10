from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import PlayerCrosswalkRow
from app.db.predictions import PredictionOutcomeRow
from app.integrations.nflverse_results import WeeklyPlayerResult
from app.services import weekly_results_scoring
from app.services.accuracy_reports import projection_accuracy_report
from app.services.prediction_ledger import record_prediction
from app.services.results_scoring import score_finalized_player_week


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
    engine.dispose()


def result(points=21.0):
    return WeeklyPlayerResult(
        player_id="gsis-1",
        season=2026,
        week=14,
        fantasy_points_ppr=points,
        source="nflverse:stats_player_week",
        source_record_id="nflverse:2026:REG:14:gsis-1",
        retrieved_at=datetime(2026, 12, 10, 12, tzinfo=UTC),
    )


def test_scoring_requires_explicit_confirmation_before_fetch(session, monkeypatch):
    def unexpected_fetch(*args, **kwargs):
        pytest.fail("feed must not be fetched without final confirmation")

    monkeypatch.setattr(weekly_results_scoring, "fetch_weekly_player_results", unexpected_fetch)

    with pytest.raises(ValueError, match="explicit final confirmation"):
        weekly_results_scoring.score_weekly_results_refresh(
            session,
            owner_id="tenant-a",
            season=2026,
            week=14,
            confirmed_final=False,
        )


def test_scoring_blocks_empty_finalized_feed(session, monkeypatch):
    monkeypatch.setattr(
        weekly_results_scoring,
        "fetch_weekly_player_results",
        lambda *args, **kwargs: [],
    )

    def unexpected_preview(*args, **kwargs):
        pytest.fail("empty feed must be rejected before reconciliation")

    monkeypatch.setattr(
        weekly_results_scoring,
        "preview_weekly_result_reconciliation",
        unexpected_preview,
    )

    with pytest.raises(ValueError, match="feed returned no rows"):
        weekly_results_scoring.score_weekly_results_refresh(
            session,
            owner_id="tenant-a",
            season=2026,
            week=14,
            confirmed_final=True,
        )


def test_scoring_preflight_blocks_correction_conflicts(session, monkeypatch):
    monkeypatch.setattr(
        weekly_results_scoring,
        "fetch_weekly_player_results",
        lambda *args, **kwargs: [result()],
    )
    monkeypatch.setattr(
        weekly_results_scoring,
        "preview_weekly_result_reconciliation",
        lambda *args, **kwargs: {"counts": {"correction_review": 1}},
    )

    def unexpected_score(*args, **kwargs):
        pytest.fail("scoring must not run when corrections need review")

    monkeypatch.setattr(weekly_results_scoring, "score_finalized_player_week", unexpected_score)

    with pytest.raises(ValueError, match="correction"):
        weekly_results_scoring.score_weekly_results_refresh(
            session,
            owner_id="tenant-a",
            season=2026,
            week=14,
            confirmed_final=True,
        )


def test_scoring_invokes_finalized_scorer_and_requires_caller_commit(session, monkeypatch):
    rows = [result()]
    retrieved = datetime(2026, 12, 10, 12, tzinfo=UTC)
    scored = {}

    monkeypatch.setattr(
        weekly_results_scoring,
        "fetch_weekly_player_results",
        lambda *args, **kwargs: rows,
    )
    monkeypatch.setattr(
        weekly_results_scoring,
        "preview_weekly_result_reconciliation",
        lambda *args, **kwargs: {"counts": {"ready_to_score": 1}},
    )

    def fake_score(session_arg, result_rows, **kwargs):
        scored.update(owner_id=kwargs["owner_id"], confirmed_final=kwargs["confirmed_final"])
        return 1

    monkeypatch.setattr(weekly_results_scoring, "score_finalized_player_week", fake_score)
    report = weekly_results_scoring.score_weekly_results_refresh(
        session,
        owner_id="tenant-a",
        season=2026,
        week=14,
        confirmed_final=True,
        retrieved_at=retrieved,
    )

    assert scored == {"owner_id": "tenant-a", "confirmed_final": True}
    assert report["status"] == "scored_pending_caller_commit"
    assert report["outcomes_created"] == 1
    assert report["scoring_performed"] is True
    assert report["caller_commit_required"] is True
    assert report["retrieved_at"] == retrieved.isoformat()


def test_full_weekly_refresh_scores_forecast_and_populates_accuracy_ledger(session, monkeypatch):
    retrieved = datetime(2026, 12, 10, 12, tzinfo=UTC)
    session.add(
        PlayerCrosswalkRow(
            provider="nflverse",
            provider_player_id="gsis-1",
            canonical_player_id="canonical-player-1",
        )
    )
    prediction = record_prediction(
        session,
        owner_id="tenant-a",
        prediction_key="week14-rb-projection",
        league_id="league-1",
        season=2026,
        week=14,
        subject_type="player",
        subject_id="canonical-player-1",
        position="RB",
        prediction_type="projection",
        scoring_format="ppr",
        predicted_value=17.5,
        confidence=0.8,
        model_version="dna-integration-test",
        evidence_snapshot={"test_fixture": "verified-final-feed"},
        issued_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
        lock_at=datetime(2026, 12, 6, 13, tzinfo=UTC),
        kickoff_at=datetime(2026, 12, 6, 13, 5, tzinfo=UTC),
    )
    second_league_prediction = record_prediction(
        session,
        owner_id="tenant-a",
        prediction_key="week14-rb-projection-second-league",
        league_id="league-2",
        season=2026,
        week=14,
        subject_type="player",
        subject_id="canonical-player-1",
        position="RB",
        prediction_type="projection",
        scoring_format="ppr",
        predicted_value=18.0,
        confidence=0.75,
        model_version="dna-integration-test",
        evidence_snapshot={"test_fixture": "same-owner-multiple-leagues"},
        issued_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
        lock_at=datetime(2026, 12, 6, 13, tzinfo=UTC),
        kickoff_at=datetime(2026, 12, 6, 13, 5, tzinfo=UTC),
    )
    other_owner_prediction = record_prediction(
        session,
        owner_id="tenant-b",
        prediction_key="week14-other-owner-projection",
        league_id="other-owner-league",
        season=2026,
        week=14,
        subject_type="player",
        subject_id="canonical-player-1",
        position="RB",
        prediction_type="projection",
        scoring_format="ppr",
        predicted_value=19.0,
        confidence=0.7,
        model_version="dna-integration-test",
        evidence_snapshot={"test_fixture": "tenant-isolation"},
        issued_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
        lock_at=datetime(2026, 12, 6, 13, tzinfo=UTC),
        kickoff_at=datetime(2026, 12, 6, 13, 5, tzinfo=UTC),
    )
    session.flush()
    monkeypatch.setattr(
        weekly_results_scoring,
        "fetch_weekly_player_results",
        lambda *args, **kwargs: [result()],
    )

    report = weekly_results_scoring.score_weekly_results_refresh(
        session,
        owner_id="tenant-a",
        season=2026,
        week=14,
        confirmed_final=True,
        retrieved_at=retrieved,
        scored_at=retrieved,
    )

    outcome = session.query(PredictionOutcomeRow).filter_by(prediction_id=prediction.id).one()
    second_league_outcome = (
        session.query(PredictionOutcomeRow)
        .filter_by(prediction_id=second_league_prediction.id)
        .one()
    )
    other_owner_outcome = (
        session.query(PredictionOutcomeRow)
        .filter_by(prediction_id=other_owner_prediction.id)
        .one_or_none()
    )
    second_league_accuracy = projection_accuracy_report(
        session,
        owner_id="tenant-a",
        season=2026,
        week=14,
        league_id="league-2",
    )
    accuracy = projection_accuracy_report(
        session,
        owner_id="tenant-a",
        season=2026,
        week=14,
        league_id="league-1",
    )

    assert report["status"] == "scored_pending_caller_commit"
    assert report["reconciliation"]["counts"]["ready_to_score"] == 1
    assert report["outcomes_created"] == 2
    assert outcome.actual_value == 21.0
    assert outcome.actual_source == "nflverse:stats_player_week"
    assert outcome.source_record_id == "nflverse:2026:REG:14:gsis-1"
    assert outcome.retrieved_at.replace(tzinfo=UTC) == retrieved
    assert second_league_outcome.actual_value == 21.0
    assert other_owner_outcome is None
    assert accuracy["count"] == 1
    assert second_league_accuracy["count"] == 1
    assert second_league_accuracy["mae"] == pytest.approx(3.0)
    assert accuracy["mae"] == pytest.approx(3.5)

    # Exact retries are idempotent across both leagues for this owner.
    assert (
        score_finalized_player_week(
            session,
            [result()],
            owner_id="tenant-a",
            confirmed_final=True,
            scored_at=retrieved,
        )
        == 0
    )

    # A changed finalized value cannot rewrite either immutable outcome.
    with pytest.raises(ValueError, match="immutable prediction outcome"):
        score_finalized_player_week(
            session,
            [result(points=22.0)],
            owner_id="tenant-a",
            confirmed_final=True,
            scored_at=retrieved,
        )

    session.refresh(outcome)
    session.refresh(second_league_outcome)
    assert outcome.actual_value == 21.0
    assert second_league_outcome.actual_value == 21.0

    # The orchestrator's real reconciliation preflight rejects the same correction
    # before it invokes the immutable scoring service.
    monkeypatch.setattr(
        weekly_results_scoring,
        "fetch_weekly_player_results",
        lambda *args, **kwargs: [result(points=22.0)],
    )
    with pytest.raises(ValueError, match="correction"):
        weekly_results_scoring.score_weekly_results_refresh(
            session,
            owner_id="tenant-a",
            season=2026,
            week=14,
            confirmed_final=True,
            retrieved_at=retrieved,
            scored_at=retrieved,
        )

    session.refresh(outcome)
    session.refresh(second_league_outcome)
    assert outcome.actual_value == 21.0
    assert second_league_outcome.actual_value == 21.0
