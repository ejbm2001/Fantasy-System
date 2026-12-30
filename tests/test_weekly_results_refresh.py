from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.integrations.nflverse_results import ResultsFeedError, WeeklyPlayerResult
from app.services import weekly_results_refresh


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
    engine.dispose()


def test_weekly_refresh_preview_fetches_and_never_scores_or_writes(session, monkeypatch):
    retrieved = datetime(2026, 12, 10, 12, tzinfo=UTC)
    rows = [
        WeeklyPlayerResult(
            player_id="gsis-unknown",
            season=2026,
            week=14,
            fantasy_points_ppr=12.5,
            source="nflverse:stats_player_week",
            source_record_id="nflverse:2026:REG:14:gsis-unknown",
            retrieved_at=retrieved,
        )
    ]
    calls = {}

    def fake_fetch(season, week, **kwargs):
        calls.update(season=season, week=week, **kwargs)
        return rows

    monkeypatch.setattr(weekly_results_refresh, "fetch_weekly_player_results", fake_fetch)
    report = weekly_results_refresh.preview_weekly_results_refresh(
        session,
        owner_id="tenant-a",
        season=2026,
        week=14,
        retrieved_at=retrieved,
    )

    assert calls["season"] == 2026
    assert calls["week"] == 14
    assert report["status"] == "preview_only"
    assert report["feed_row_count"] == 1
    assert report["reconciliation"]["counts"] == {"unmapped_player": 1}
    assert report["scoring_performed"] is False
    assert report["final_confirmation_required_to_score"] is True
    assert report["writes_performed"] == 0
    assert report["retrieved_at"] == retrieved.isoformat()


def test_empty_feed_still_records_retrieval_timestamp(session, monkeypatch):
    calls = {}

    def empty_fetch(season, week, **kwargs):
        calls.update(kwargs)
        return []

    monkeypatch.setattr(weekly_results_refresh, "fetch_weekly_player_results", empty_fetch)
    report = weekly_results_refresh.preview_weekly_results_refresh(
        session, owner_id="tenant-a", season=2026, week=14
    )

    assert calls["retrieved_at"].tzinfo is not None
    assert report["retrieved_at"] == calls["retrieved_at"].isoformat()
    assert report["feed_row_count"] == 0
    assert report["writes_performed"] == 0


def test_weekly_refresh_preview_propagates_feed_failure(session, monkeypatch):
    def fail_fetch(*args, **kwargs):
        raise ResultsFeedError("feed unavailable")

    monkeypatch.setattr(weekly_results_refresh, "fetch_weekly_player_results", fail_fetch)

    with pytest.raises(ResultsFeedError, match="feed unavailable"):
        weekly_results_refresh.preview_weekly_results_refresh(
            session, owner_id="tenant-a", season=2026, week=14
        )


def test_weekly_refresh_preview_requires_owner_before_fetch(session, monkeypatch):
    def unexpected_fetch(*args, **kwargs):
        pytest.fail("fetch must not run without an owner scope")

    monkeypatch.setattr(weekly_results_refresh, "fetch_weekly_player_results", unexpected_fetch)

    with pytest.raises(ValueError, match="owner_id"):
        weekly_results_refresh.preview_weekly_results_refresh(
            session, owner_id="", season=2026, week=14
        )
