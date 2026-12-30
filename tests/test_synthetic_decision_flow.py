"""Offline synthetic decision-flow acceptance: league truth -> roster eligibility -> decisions.

These tests deliberately use local fixtures only. They prove service composition and
fail-closed eligibility behavior, not provider connectivity or recommendation accuracy.
"""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import LeagueProfileRow, LeagueRosterPlayerRow
from app.services.decision_engine import (
    PlayerProjection,
    ScoringFormat,
    StartSitComparisonInput,
    compare_start_sit,
)
from app.services.matchup_scenarios import analyze_matchup_scenarios
from app.services.roster_eligibility import evaluate_lineup_eligibility

NOW = datetime.now(UTC)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
    engine.dispose()


def seed_verified_league_and_roster(session):
    session.add(
        LeagueProfileRow(
            owner_id="alice",
            provider="yahoo",
            provider_user_id="yahoo-user-alice",
            provider_league_id="league-2026",
            provider_team_id="team-alice",
            season=2026,
            configuration={
                "roster_positions": [
                    {"position": "RB", "count": 1},
                    {"position": "W/R/T", "count": 1},
                ],
                "scoring_format": "ppr",
            },
            configuration_hash="a" * 64,
            verification_state="verified",
            retrieved_at=NOW - timedelta(minutes=2),
        )
    )
    for player_id, position in (
        ("alice-rb-1", "RB"),
        ("alice-rb-2", "RB"),
    ):
        session.add(
            LeagueRosterPlayerRow(
                owner_id="alice",
                provider="yahoo",
                provider_user_id="yahoo-user-alice",
                provider_league_id="league-2026",
                season=2026,
                canonical_player_id=player_id,
                position=position,
                eligible_positions=[position, "W/R/T"],
                verification_state="verified",
                source_provider="yahoo",
                source_record_id=f"synthetic-roster:{player_id}",
                retrieved_at=NOW - timedelta(minutes=1),
            )
        )
    session.flush()


def test_synthetic_flow_from_verified_roster_to_start_sit_and_matchup(session):
    seed_verified_league_and_roster(session)

    eligibility = evaluate_lineup_eligibility(
        session,
        owner_id="alice",
        provider="yahoo",
        league_id="league-2026",
        season=2026,
        player_ids=["alice-rb-1", "alice-rb-2"],
        lineup_slot="RB",
        now=NOW,
    )
    assert {player: result["status"] for player, result in eligibility.items()} == {
        "alice-rb-1": "allow",
        "alice-rb-2": "allow",
    }

    kickoff = NOW + timedelta(hours=2)
    comparison = StartSitComparisonInput(
        league_id="league-2026",
        league_configuration_hash="a" * 64,
        league_truth_verified=True,
        league_truth_retrieved_at=NOW - timedelta(minutes=2),
        scoring_format=ScoringFormat.PPR,
        lineup_slot="RB",
        recommended_candidate=PlayerProjection(
            player_id="alice-rb-1",
            projected_points=18.5,
            standard_deviation=4.0,
            source="synthetic-test-feed",
            source_record_id="projection:alice-rb-1",
            retrieved_at=NOW - timedelta(minutes=1),
            kickoff_at=kickoff,
        ),
        alternative_candidate=PlayerProjection(
            player_id="alice-rb-2",
            projected_points=15.0,
            standard_deviation=4.0,
            source="synthetic-test-feed",
            source_record_id="projection:alice-rb-2",
            retrieved_at=NOW - timedelta(minutes=1),
            kickoff_at=kickoff,
        ),
        recommended_eligibility_verified=(
            eligibility["alice-rb-1"]["status"] == "allow"
        ),
        alternative_eligibility_verified=(
            eligibility["alice-rb-2"]["status"] == "allow"
        ),
        decision_gate_passed=True,
        lock_at=kickoff,
        recommended_kickoff_at=kickoff,
        alternative_kickoff_at=kickoff,
    )
    start_sit = compare_start_sit(comparison, now=NOW)
    assert start_sit["preferred_player_id"] == "alice-rb-1"
    assert start_sit["probability_recommended_candidate_outscores_alternative"] is not None
    assert start_sit["is_team_win_probability"] is False
    assert start_sit["probability_basis"] == "normal_approximation_uncalibrated"

    matchup = {
        "league_id": "league-2026",
        "league_configuration_hash": "a" * 64,
        "league_truth_verified": True,
        "scoring_format": "ppr",
        "slot_counts": {"RB": 1},
        "user_lineup": {
            "RB": [
                {
                    "player_id": "alice-rb-1",
                    "eligible_slots": ["RB", "W/R/T"],
                    "eligibility_verified": True,
                }
            ]
        },
        "opponent_lineup": {
            "RB": [
                {
                    "player_id": "opponent-rb-1",
                    "eligible_slots": ["RB", "W/R/T"],
                    "eligibility_verified": True,
                }
            ]
        },
        "scenarios": [
            {
                "label": "user-rb-outperforms",
                "probability": 0.6,
                "player_points": {"alice-rb-1": 22.0, "opponent-rb-1": 18.0},
            },
            {
                "label": "opponent-rb-outperforms",
                "probability": 0.4,
                "player_points": {"alice-rb-1": 14.0, "opponent-rb-1": 19.0},
            },
        ],
        "issued_at": NOW - timedelta(minutes=1),
        "lock_at": NOW + timedelta(hours=1),
        "event_cutoff_at": NOW + timedelta(hours=4),
    }
    result = analyze_matchup_scenarios(matchup, now=NOW)
    assert result["user_win_probability"] == pytest.approx(0.6)
    assert result["opponent_win_probability"] == pytest.approx(0.4)
    assert result["is_calibrated"] is False


def test_synthetic_flow_blocks_stale_or_unverified_roster_before_decision(session):
    seed_verified_league_and_roster(session)
    player = session.query(LeagueRosterPlayerRow).filter_by(
        canonical_player_id="alice-rb-1"
    ).one()
    player.verification_state = "partial"
    session.flush()

    result = evaluate_lineup_eligibility(
        session,
        owner_id="alice",
        provider="yahoo",
        league_id="league-2026",
        season=2026,
        player_ids=["alice-rb-1"],
        lineup_slot="RB",
        now=NOW,
    )["alice-rb-1"]
    assert result["status"] == "block"
    assert "roster eligibility is not verified" in result["reasons"]


@pytest.mark.parametrize("lineup_slot", ["QB", "RB", "WR", "TE", "K", "DEF", "W/R/T"])
@pytest.mark.parametrize(
    "scoring_format",
    [ScoringFormat.PPR, ScoringFormat.HALF_PPR, ScoringFormat.NON_PPR, ScoringFormat.CUSTOM],
)
def test_synthetic_start_sit_matrix_covers_positions_and_scoring_formats(
    lineup_slot, scoring_format
):
    """Every supported slot/format combination preserves the supplied league context."""
    kickoff = NOW + timedelta(hours=2)
    comparison = StartSitComparisonInput(
        league_id="synthetic-matrix-league",
        league_configuration_hash="b" * 64,
        league_truth_verified=True,
        league_truth_retrieved_at=NOW - timedelta(minutes=2),
        scoring_format=scoring_format,
        lineup_slot=lineup_slot,
        recommended_candidate=PlayerProjection(
            player_id="synthetic-recommended",
            projected_points=16.0,
            standard_deviation=3.5,
            source="SYNTHETIC fixture only",
            source_record_id=f"synthetic:{lineup_slot}:{scoring_format}:a",
            retrieved_at=NOW - timedelta(minutes=1),
            kickoff_at=kickoff,
        ),
        alternative_candidate=PlayerProjection(
            player_id="synthetic-alternative",
            projected_points=14.0,
            standard_deviation=3.0,
            source="SYNTHETIC fixture only",
            source_record_id=f"synthetic:{lineup_slot}:{scoring_format}:b",
            retrieved_at=NOW - timedelta(minutes=1),
            kickoff_at=kickoff,
        ),
        recommended_eligibility_verified=True,
        alternative_eligibility_verified=True,
        decision_gate_passed=True,
        lock_at=kickoff,
        recommended_kickoff_at=kickoff,
        alternative_kickoff_at=kickoff,
    )

    result = compare_start_sit(comparison, now=NOW)

    assert result["scoring_format"] == scoring_format.value
    assert result["lineup_slot"] == lineup_slot
    assert result["preferred_player_id"] == "synthetic-recommended"
    assert result["probability_recommended_candidate_outscores_alternative"] is not None
    assert result["is_team_win_probability"] is False


@pytest.mark.parametrize("scoring_format", ["ppr", "half_ppr", "non_ppr", "custom"])
def test_synthetic_matchup_matrix_requires_complete_qb_rb_wr_te_k_dst_lineups(
    scoring_format,
):
    """The evaluator scores only explicit joint outcomes for every configured slot."""
    slots = ("QB", "RB", "WR", "TE", "K", "DEF")
    user_lineup = {
        slot: [{
            "player_id": f"user-{slot.lower()}",
            "eligible_slots": [slot],
            "eligibility_verified": True,
        }]
        for slot in slots
    }
    opponent_lineup = {
        slot: [{
            "player_id": f"opponent-{slot.lower()}",
            "eligible_slots": [slot],
            "eligibility_verified": True,
        }]
        for slot in slots
    }
    all_players = [
        assignment["player_id"]
        for lineup in (user_lineup, opponent_lineup)
        for assignments in lineup.values()
        for assignment in assignments
    ]
    user_wins = {player_id: (20.0 if player_id.startswith("user-") else 10.0)
                 for player_id in all_players}
    opponent_wins = {player_id: (10.0 if player_id.startswith("user-") else 20.0)
                     for player_id in all_players}
    matchup = {
        "league_id": f"synthetic-{scoring_format}",
        "league_configuration_hash": "c" * 64,
        "league_truth_verified": True,
        "scoring_format": scoring_format,
        "slot_counts": {slot: 1 for slot in slots},
        "user_lineup": user_lineup,
        "opponent_lineup": opponent_lineup,
        "scenarios": [
            {"label": "SYNTHETIC-user-win", "probability": 0.55,
             "player_points": user_wins},
            {"label": "SYNTHETIC-opponent-win", "probability": 0.45,
             "player_points": opponent_wins},
        ],
        "issued_at": NOW - timedelta(minutes=1),
        "lock_at": NOW + timedelta(hours=1),
        "event_cutoff_at": NOW + timedelta(hours=4),
    }

    result = analyze_matchup_scenarios(matchup, now=NOW)

    assert result["scoring_format"] == scoring_format
    assert result["user_win_probability"] == pytest.approx(0.55)
    assert result["opponent_win_probability"] == pytest.approx(0.45)
    assert result["tie_probability"] == 0
    assert result["is_calibrated"] is False


def test_synthetic_matchup_matrix_blocks_incomplete_joint_outcome_coverage():
    from app.services.matchup_scenarios import MatchupScenarioInput

    slots = ("QB", "RB")
    user_lineup = {
        slot: [{"player_id": f"user-{slot}", "eligible_slots": [slot],
                "eligibility_verified": True}]
        for slot in slots
    }
    opponent_lineup = {
        slot: [{"player_id": f"opponent-{slot}", "eligible_slots": [slot],
                "eligibility_verified": True}]
        for slot in slots
    }
    matchup = {
        "league_id": "synthetic-incomplete",
        "league_configuration_hash": "d" * 64,
        "league_truth_verified": True,
        "scoring_format": "ppr",
        "slot_counts": {"QB": 1, "RB": 1},
        "user_lineup": user_lineup,
        "opponent_lineup": opponent_lineup,
        "scenarios": [
            {"label": "SYNTHETIC-a", "probability": 0.5,
             "player_points": {"user-QB": 20, "user-RB": 10,
                               "opponent-QB": 15, "opponent-RB": 10}},
            {"label": "SYNTHETIC-b", "probability": 0.5,
             "player_points": {"user-QB": 10, "user-RB": 10,
                               "opponent-QB": 20}},
        ],
        "issued_at": NOW - timedelta(minutes=1),
        "lock_at": NOW + timedelta(hours=1),
        "event_cutoff_at": NOW + timedelta(hours=4),
    }

    with pytest.raises(ValueError, match="exactly every player"):
        MatchupScenarioInput.model_validate(matchup)
