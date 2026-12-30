from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import LeagueProfileRow, LeagueRosterPlayerRow
from app.services.waiver_availability import WaiverPoolSnapshot
from app.services.waiver_optimizer import (
    WaiverEvidence,
    WaiverOptimizationInput,
    WaiverPlayerContext,
    WaiverScenario,
)
from app.services.waiver_ranking import rank_waiver_candidates
from app.services.dna_orchestrator import orchestrate_waiver_ranking

NOW = datetime(2026, 12, 9, 12, tzinfo=UTC)


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(LeagueProfileRow(
            owner_id="tenant-a", provider="yahoo", provider_user_id="yahoo-user-1",
            provider_league_id="league-a", provider_team_id="team-1", season=2026,
            configuration={"roster": {"RB": 2}}, configuration_hash="a" * 64,
            verification_state="verified", retrieved_at=NOW - timedelta(minutes=10),
        ))
        db.add(LeagueRosterPlayerRow(
            owner_id="tenant-a", provider="yahoo", provider_user_id="yahoo-user-1",
            provider_league_id="league-a", season=2026, canonical_player_id="player-drop",
            position="RB", eligible_positions=["RB"], verification_state="verified",
            source_provider="yahoo", source_record_id="yahoo-player-drop",
            retrieved_at=NOW - timedelta(minutes=10),
        ))
        db.flush()
        yield db
    engine.dispose()


def make_pool(**overrides):
    values = {
        "owner_id": "tenant-a", "provider": "yahoo", "provider_user_id": "yahoo-user-1",
        "provider_league_id": "league-a", "season": 2026, "source_provider": "yahoo",
        "source_record_id": "yahoo-waiver-pool-1", "verification_state": "verified",
        "complete": True, "retrieved_at": NOW - timedelta(minutes=5),
        "available_player_ids": ("player-add-a", "player-add-b"),
    }
    values.update(overrides)
    return WaiverPoolSnapshot(**values)


def make_player(player_id, position="RB", bye_weeks=None):
    evidence = [
        WaiverEvidence(
            category=category, source=f"test-{category}",
            source_record_id=f"{player_id}-{category}", retrieved_at=NOW,
            state="verified", confidence=0.9,
        )
        for category in (
            "team_assignment", "transaction", "injury", "depth_chart",
            "player_usage", "opponent_defense", "schedule",
        )
    ]
    return WaiverPlayerContext(
        player_id=player_id, position=position, nfl_team="BUF",
        snap_share=0.7, carry_share=0.6,
        role_summary="Verified test role", schedule_opponents=["KC", "NYJ"],
        bye_weeks=bye_weeks or [], evidence=evidence,
    )


def make_decision(player_id, weekly_points, *, bye_weeks=None):
    return WaiverOptimizationInput(
        owner_id="tenant-a", provider="yahoo", league_id="league-a", season=2026,
        week=14, league_configuration_hash="a" * 64, move_intent="temporary",
        short_term_weeks=1, positional_need="critical", waiver_priority=1,
        add_player=make_player(player_id, bye_weeks=bye_weeks),
        drop_player=make_player("player-drop"),
        scenarios=[
            WaiverScenario(
                name="base", probability=0.7,
                add_weekly_points=weekly_points, drop_weekly_points=[8, 8],
            ),
            WaiverScenario(
                name="downside", probability=0.3,
                add_weekly_points=[7, 7], drop_weekly_points=[8, 8],
            ),
        ],
        checked_at=NOW,
    )


def candidate(decision, *, game_state="not_started", verification="verified"):
    return {
        "decision": decision,
        "game_state": game_state,
        "game_state_source": "test-schedule",
        "game_state_record_id": f"{decision.add_player.player_id}-game",
        "game_state_retrieved_at": NOW - timedelta(minutes=5),
        "game_state_verification": verification,
    }


def test_ranks_available_candidates_by_position_and_expected_short_term_value(session):
    result = rank_waiver_candidates(
        session,
        [
            candidate(make_decision("player-add-a", [15, 10])),
            candidate(make_decision("player-add-b", [10, 10])),
        ],
        pool=make_pool(),
        now=NOW,
    )
    rows = result["rankings"]["RB"]
    assert [row["player_id"] for row in rows] == ["player-add-a", "player-add-b"]
    assert [row["rank"] for row in rows] == [1, 2]
    assert rows[0]["ranking_basis"] == "expected_short_term_delta"
    assert rows[0]["scenario_probability_calibrated"] is False


def test_excludes_started_unknown_unverified_and_bye_candidates(session):
    result = rank_waiver_candidates(
        session,
        [
            candidate(make_decision("player-add-a", [15, 10]), game_state="in_progress"),
            candidate(make_decision("player-add-b", [15, 10]), verification="inferred"),
        ],
        pool=make_pool(),
        now=NOW,
    )
    assert result["rankings"]["RB"] == []
    assert {item["reason"] for item in result["excluded_candidates"]} == {
        "game_in_progress", "game_state_not_verified",
    }


def test_requires_complete_pool_and_rejects_mixed_league_scope(session):
    with pytest.raises(ValueError, match="complete provider-verified"):
        rank_waiver_candidates(
            session, [candidate(make_decision("player-add-a", [15, 10]))],
            pool=make_pool(complete=False), now=NOW,
        )
    second = make_decision("player-add-b", [15, 10]).model_copy(update={"league_id": "other-league"})
    with pytest.raises(ValueError, match="same exact owner/league/week"):
        rank_waiver_candidates(
            session,
            [candidate(make_decision("player-add-a", [15, 10])), candidate(second)],
            pool=make_pool(), now=NOW,
        )


def test_excludes_bye_and_stale_game_state(session):
    result = rank_waiver_candidates(
        session,
        [
            candidate(make_decision("player-add-a", [15, 10], bye_weeks=[14])),
            {
                **candidate(make_decision("player-add-b", [15, 10])),
                "game_state_retrieved_at": NOW - timedelta(hours=7),
            },
        ],
        pool=make_pool(),
        now=NOW,
    )
    assert result["rankings"]["RB"] == []
    assert {item["reason"] for item in result["excluded_candidates"]} == {
        "bye_week", "game_state_stale_or_future_dated",
    }



def test_central_orchestrator_enforces_authenticated_owner_and_marks_review_only(session):
    result = orchestrate_waiver_ranking(
        session,
        [candidate(make_decision("player-add-a", [15, 10]))],
        pool=make_pool(),
        authenticated_owner_id="tenant-a",
        now=NOW,
    )
    assert result["status"] == "evaluated"
    assert result["orchestrator_version"] == "dna-central-orchestrator-v1"
    assert result["decision_authority"] == "human_review_required"
    assert result["execution"] == "not_performed"


def test_central_orchestrator_rejects_cross_tenant_candidate_before_ranking(session):
    foreign = make_decision("player-add-a", [15, 10]).model_copy(
        update={"owner_id": "tenant-b"}
    )
    with pytest.raises(PermissionError, match="authenticated owner"):
        orchestrate_waiver_ranking(
            session,
            [candidate(foreign)],
            pool=make_pool(),
            authenticated_owner_id="tenant-a",
            now=NOW,
        )


def test_central_orchestrator_rejects_foreign_waiver_pool(session):
    with pytest.raises(PermissionError, match="waiver pool"):
        orchestrate_waiver_ranking(
            session,
            [candidate(make_decision("player-add-a", [15, 10]))],
            pool=make_pool(owner_id="tenant-b"),
            authenticated_owner_id="tenant-a",
            now=NOW,
        )
