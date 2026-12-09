from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.integrations.nflverse_results import WeeklyPlayerResult
from app.services import weekly_results_scoring


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
    engine.dispose()


def result():
    return WeeklyPlayerResult(
        player_id="gsis-1",
        season=2026,
        week=14,
        fantasy_points_ppr=21.0,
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

    monkeypatch.setattr(
        weekly_results_scoring, "score_finalized_player_week", unexpected_score
    )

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

    monkeypatch.setattr(
        weekly_results_scoring, "score_finalized_player_week", fake_score
    )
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
