from datetime import UTC, datetime, timedelta

import pytest

from app.services.dna_orchestrator import (
    IntelligenceSignal,
    orchestrate_matchup_decision,
)
from app.services.league_truth_gate import (
    DecisionKind,
    DecisionRequest,
    LeagueScope,
    LeagueTruthSnapshot,
)


NOW = datetime(2026, 12, 29, 18, tzinfo=UTC)
SCOPE = LeagueScope(
    owner_id="owner-1",
    provider="yahoo",
    sport="nfl",
    league_id="league-1",
    season=2026,
    team_id="team-8",
)


def truth_snapshot(**overrides):
    values = dict(
        scope=SCOPE,
        retrieved_at=NOW - timedelta(minutes=2),
        verification_state="provider_verified",
        complete=True,
        roster_player_ids=frozenset({"player-a", "player-b"}),
        available_player_ids=frozenset(),
        evidence_times={
            "roster": NOW - timedelta(minutes=2),
            "settings": NOW - timedelta(hours=1),
            "player_news": NOW - timedelta(minutes=2),
        },
        player_status={"player-a": "active", "player-b": "active"},
        scoring_settings_verified=True,
    )
    values.update(overrides)
    return LeagueTruthSnapshot(**values)


def request(**overrides):
    values = dict(
        scope=SCOPE,
        kind=DecisionKind.START_SIT,
        evaluated_at=NOW,
        relevant_player_ids=frozenset({"player-a", "player-b"}),
    )
    values.update(overrides)
    return DecisionRequest(**values)


def candidate(player_id, opponent):
    common = {
        "source": "fixture-provider",
        "source_record_id": f"{player_id}-record",
        "retrieved_at": NOW - timedelta(minutes=5),
        "confidence": 0.9,
    }
    return {
        "player_id": player_id,
        "opponent_team": opponent,
        "usage": {
            **common,
            "player_id": player_id,
            "snap_share": 0.8,
            "route_participation": 0.75,
            "target_share": 0.2,
            "carries_per_game": 4,
            "red_zone_touches_per_game": 1,
            "role": "starter",
        },
        "opponent": {
            **common,
            "team": opponent,
            "pressure_rate": 0.25,
            "sack_rate": 0.07,
            "rush_yards_allowed_per_carry": 4.2,
            "te_yards_allowed_per_route": 1.3,
            "explosive_pass_rate_allowed": 0.1,
            "red_zone_td_rate_allowed": 0.55,
        },
        "availability": {
            **common,
            "player_id": player_id,
            "player_status": "active",
            "quarterback_availability": 1,
            "offensive_line_availability": 1,
            "key_weapon_availability": 1,
            "opponent_front_seven_availability": 1,
            "opponent_secondary_availability": 1,
        },
    }


def scenario_input(**overrides):
    values = {
        "league_id": "league-1",
        "league_configuration_hash": "a" * 64,
        "league_truth_verified": False,
        "league_truth_retrieved_at": NOW - timedelta(minutes=2),
        "scoring_format": "ppr",
        "lineup_slot": "W/R/T",
        "recommended_player_id": "player-a",
        "alternative_player_id": "player-b",
        "recommended_eligibility_verified": True,
        "alternative_eligibility_verified": True,
        "evidence_gate_passed": False,
        "candidate_evidence": [
            candidate("player-a", "BUF"),
            candidate("player-b", "MIA"),
        ],
        "pair_scenarios": [
            {"label": "a-high-b-low", "probability": 0.5, "recommended_points": 20, "alternative_points": 10},
            {"label": "a-low-b-high", "probability": 0.5, "recommended_points": 10, "alternative_points": 20},
        ],
        "team_scenarios": [
            {"label": "win", "probability": 0.6, "team_points": 110, "opponent_points": 100},
            {"label": "loss", "probability": 0.4, "team_points": 95, "opponent_points": 105},
        ],
        "lock_at": NOW + timedelta(hours=2),
        "recommended_kickoff_at": NOW + timedelta(hours=3),
        "alternative_kickoff_at": NOW + timedelta(hours=4),
    }
    values.update(overrides)
    return values


def test_orchestrator_overrides_untrusted_gate_booleans_and_runs_analysis():
    result = orchestrate_matchup_decision(
        truth_snapshot(),
        request(),
        scenario_input(),
        now=NOW,
    )
    assert result["status"] == "ready_for_review"
    assert result["truth_gate"]["status"] == "allow_for_review"
    assert result["analysis"]["expected_point_differential"] == 0
    assert result["analysis"]["team_win_probability"] is None
    assert result["analysis"]["team_probability_status"].startswith("withheld")
    assert result["execution"] == "not_performed"


def test_orchestrator_blocks_fixture_or_mismatched_league_truth():
    snapshot = truth_snapshot(verification_state="fixture_unverified")
    result = orchestrate_matchup_decision(snapshot, request(), scenario_input(), now=NOW)
    assert result["status"] == "blocked"
    assert "SNAPSHOT_NOT_PROVIDER_VERIFIED" in result["truth_gate"]["reason_codes"]
    assert result["analysis"] is None


def test_orchestrator_rejects_scenario_from_another_league():
    payload = scenario_input(league_id="other-league")
    with pytest.raises(ValueError, match="does not match"):
        orchestrate_matchup_decision(truth_snapshot(), request(), payload, now=NOW)


def test_orchestrator_rejects_player_not_in_league_decision_scope():
    payload = scenario_input(alternative_player_id="unrelated-player")
    with pytest.raises(ValueError, match="included in the league-truth"):
        orchestrate_matchup_decision(truth_snapshot(), request(), payload, now=NOW)


def test_supplemental_intelligence_is_provenance_only():
    signal = IntelligenceSignal(
        module="impact_graph",
        status="inferred",
        summary="Role opportunity may rise after teammate injury.",
        source="NFL transaction feed",
        source_record_id="transaction-123",
        retrieved_at=NOW - timedelta(minutes=3),
    )
    result = orchestrate_matchup_decision(
        truth_snapshot(), request(), scenario_input(),
        now=NOW, intelligence_signals=[signal],
    )
    assert result["analysis"]["intelligence_signals"][0]["effect_on_projection"] == "none"
    assert result["analysis"]["intelligence_signals"][0]["effect_on_probability"] == "none"


def test_orchestrator_rejects_future_dated_intelligence_signal():
    signal = IntelligenceSignal(
        module="weather",
        status="inferred",
        summary="Forecast wind.",
        source="Open-Meteo",
        source_record_id="forecast-1",
        retrieved_at=NOW + timedelta(minutes=1),
    )
    with pytest.raises(ValueError, match="future-dated"):
        orchestrate_matchup_decision(
            truth_snapshot(), request(), scenario_input(),
            now=NOW, intelligence_signals=[signal],
        )


def test_team_probability_requires_full_verified_roster_coverage():
    snapshot = truth_snapshot(
        all_teams_complete=True,
        opponent_roster_complete=True,
    )
    result = orchestrate_matchup_decision(
        snapshot, request(), scenario_input(),
        now=NOW,
        required_lineup_player_ids=frozenset({"player-a", "player-b"}),
    )
    assert result["analysis"]["team_win_probability"] == 0.6
    assert result["analysis"]["team_probability_status"] == "scenario_estimate_uncalibrated"
