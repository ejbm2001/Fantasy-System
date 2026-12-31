from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from app.services.matchup_lineup_optimizer import (
    MODEL_VERSION,
    optimize_matchup_lineup,
)

NOW = datetime(2026, 12, 31, 12, tzinfo=UTC)


def payload(**overrides):
    value = {
        "league_id": "league-1",
        "team_id": "team-1",
        "opponent_team_id": "team-2",
        "season": 2026,
        "week": 17,
        "league_truth_verified": True,
        "scoring_configuration_hash": "a" * 64,
        "as_of": NOW,
        "lineup_lock_at": NOW + timedelta(hours=1),
        "scenario_generated_at": NOW - timedelta(minutes=1),
        "scenario_model_version": "joint-outcome-test-v1",
        "scenario_source_snapshot_sha256": "b" * 64,
        "scenario_source_record_ids": ["scenario-set-1"],
        "slot_counts": {"QB": 1, "FLEX": 1},
        "roster": [
            {"player_id": "qb", "eligible_positions": ["QB"], "availability_status": "active", "availability_verified": True},
            {"player_id": "safe", "eligible_positions": ["RB"], "availability_status": "active", "availability_verified": True},
            {"player_id": "boom", "eligible_positions": ["WR"], "availability_status": "active", "availability_verified": True},
            {"player_id": "out", "eligible_positions": ["RB"], "availability_status": "out", "availability_verified": True},
            {"player_id": "bye", "eligible_positions": ["RB"], "availability_status": "bye", "availability_verified": True},
            {"player_id": "played", "eligible_positions": ["RB"], "availability_status": "played", "availability_verified": True},
        ],
        "opponent_lineup": {"QB1": "opp", "FLEX1": "opp-flex"},
        "opponent_eligible_positions": {"opp": ["QB"], "opp-flex": ["WR"]},
        "locked_assignments": {"QB1": "qb"},
        "scenarios": [
            {"label": "boom-game", "probability": 0.6,
             "player_points": {"qb": 15, "safe": 5, "boom": 20, "out": 0, "bye": 0, "played": 0, "opp": 30, "opp-flex": 0}},
            {"label": "safe-game", "probability": 0.4,
             "player_points": {"qb": 15, "safe": 30, "boom": 0, "out": 0, "bye": 0, "played": 0, "opp": 25, "opp-flex": 0}},
        ],
    }
    value.update(overrides)
    return value


def test_optimizer_maximizes_matchup_win_probability_not_expected_points():
    result = optimize_matchup_lineup(payload())
    assert result["model_version"] == MODEL_VERSION
    assert result["objective"] == "maximize_scenario_weighted_matchup_win_probability"
    assert result["user_win_probability"] == pytest.approx(0.6)
    assert result["starters"] == [
        {"slot": "QB1", "player_id": "qb", "locked": True},
        {"slot": "FLEX1", "player_id": "boom", "locked": False},
    ]
    assert result["expected_points_optimal_alternative"]["player_ids"] == ["qb", "safe"]


def test_optimizer_excludes_out_and_bye_players():
    result = optimize_matchup_lineup(payload())
    assert not {"out", "bye", "played"}.intersection(row["player_id"] for row in result["starters"])


def test_optimizer_rejects_unverified_league_truth():
    with pytest.raises(ValidationError, match="verified league truth"):
        optimize_matchup_lineup(payload(league_truth_verified=False))


def test_optimizer_rejects_unverified_or_unknown_availability():
    roster = payload()["roster"]
    roster[1]["availability_verified"] = False
    with pytest.raises(ValidationError, match="verified availability"):
        optimize_matchup_lineup(payload(roster=roster))
    roster[1]["availability_verified"] = True
    roster[1]["availability_status"] = "unknown"
    with pytest.raises(ValidationError, match="verified availability"):
        optimize_matchup_lineup(payload(roster=roster))


def test_optimizer_preserves_locked_players_and_rejects_invalid_locked_slots():
    result = optimize_matchup_lineup(payload())
    assert result["starters"][0]["player_id"] == "qb"
    with pytest.raises(ValidationError, match="not eligible"):
        optimize_matchup_lineup(payload(locked_assignments={"QB1": "safe"}))


def test_optimizer_fails_closed_when_candidate_search_cap_is_exceeded():
    with pytest.raises(ValueError, match="candidate-set cap exceeded"):
        optimize_matchup_lineup(payload(max_candidate_sets=1))


def test_optimizer_rejects_incomplete_joint_player_distributions():
    scenarios = payload()["scenarios"]
    scenarios[0]["player_points"].pop("boom")
    with pytest.raises(ValidationError, match="every scenario"):
        optimize_matchup_lineup(payload(scenarios=scenarios))


def test_optimizer_rejects_probabilities_that_do_not_sum_to_one():
    scenarios = payload()["scenarios"]
    scenarios[0]["probability"] = 0.5
    with pytest.raises(ValidationError, match="sum to one"):
        optimize_matchup_lineup(payload(scenarios=scenarios))


def test_optimizer_uses_flex_eligibility_without_double_starting_players():
    data = payload(slot_counts={"QB": 1, "RB": 1, "FLEX": 1},
                  opponent_lineup={"QB1": "opp", "RB1": "opp-rb", "FLEX1": "opp-flex"},
                  opponent_eligible_positions={"opp": ["QB"], "opp-rb": ["RB"], "opp-flex": ["WR"]})
    data["roster"].append({
        "player_id": "rb2", "eligible_positions": ["RB"], "availability_status": "active",
        "availability_verified": True,
    })
    for scenario in data["scenarios"]:
        scenario["player_points"]["rb2"] = 12
        scenario["player_points"]["opp-rb"] = 0
    result = optimize_matchup_lineup(data)
    player_ids = [row["player_id"] for row in result["starters"]]
    assert len(player_ids) == len(set(player_ids)) == 3


def test_optimizer_rejects_opponent_lineup_slot_or_eligibility_mismatch():
    with pytest.raises(ValidationError, match="exact configured slot set"):
        optimize_matchup_lineup(payload(opponent_lineup={"QB1": "opp", "BENCH": "opp-flex"}))
    with pytest.raises(ValidationError, match="not verified eligible"):
        optimize_matchup_lineup(payload(opponent_eligible_positions={"opp": ["WR"], "opp-flex": ["WR"]}))


def test_optimizer_rejects_missing_opponent_eligibility_evidence():
    with pytest.raises(ValidationError, match="eligibility must cover"):
        optimize_matchup_lineup(payload(opponent_eligible_positions={}))


def test_optimizer_accepts_negative_fantasy_points_from_turnovers_or_defense_scoring():
    data = payload()
    for scenario in data["scenarios"]:
        scenario["player_points"]["out"] = -3.0
        scenario["player_points"]["opp"] = -2.0
    result = optimize_matchup_lineup(data)
    assert result["scenario_count"] == 2


def test_optimizer_rejects_boolean_probability_or_point_values():
    scenarios = payload()["scenarios"]
    scenarios[0]["probability"] = True
    with pytest.raises(ValidationError, match="not boolean"):
        optimize_matchup_lineup(payload(scenarios=scenarios))
    scenarios = payload()["scenarios"]
    scenarios[0]["player_points"]["safe"] = True
    with pytest.raises(ValidationError, match="not boolean"):
        optimize_matchup_lineup(payload(scenarios=scenarios))


def test_optimizer_preserves_already_played_player_only_when_slot_is_locked():
    data = payload()
    next(player for player in data["roster"] if player["player_id"] == "qb")["availability_status"] = "played"
    result = optimize_matchup_lineup(data)
    assert result["starters"][0]["player_id"] == "qb"
    assert result["starters"][0]["locked"] is True


def test_optimizer_rejects_locked_unavailable_player():
    data = payload()
    next(player for player in data["roster"] if player["player_id"] == "qb")["availability_status"] = "out"
    with pytest.raises(ValidationError, match="available roster"):
        optimize_matchup_lineup(data)


def test_optimizer_rejects_same_user_and_opponent_team_identity():
    with pytest.raises(ValidationError, match="identities must differ"):
        optimize_matchup_lineup(payload(opponent_team_id="team-1"))


def test_optimizer_rejects_future_or_stale_scenario_distribution():
    with pytest.raises(ValidationError, match="generated after decision cutoff"):
        optimize_matchup_lineup(payload(scenario_generated_at=NOW + timedelta(seconds=1)))
    with pytest.raises(ValidationError, match="scenario distribution is stale"):
        optimize_matchup_lineup(payload(scenario_generated_at=NOW - timedelta(minutes=16)))


def test_optimizer_requires_unique_scenario_source_record_provenance():
    with pytest.raises(ValidationError, match="unique and nonblank"):
        optimize_matchup_lineup(payload(scenario_source_record_ids=["same", "same"]))
    with pytest.raises(ValidationError, match="unique and nonblank"):
        optimize_matchup_lineup(payload(scenario_source_record_ids=[""]))


def test_optimizer_rejects_blank_identity_fields():
    with pytest.raises(ValidationError, match="identities must be nonblank"):
        optimize_matchup_lineup(payload(scenario_model_version=" "))
    with pytest.raises(ValidationError, match="identities must be nonblank"):
        optimize_matchup_lineup(payload(team_id=" "))


def test_optimizer_fails_closed_when_scenario_evaluation_budget_is_exceeded():
    with pytest.raises(ValueError, match="scenario evaluation budget exceeded"):
        optimize_matchup_lineup(payload(max_candidate_scenario_evaluations=1))


def test_optimizer_supports_superflex_eligibility_for_qb_rb_wr_te():
    data = payload(
        slot_counts={"QB": 1, "SUPERFLEX": 1},
        opponent_lineup={"QB1": "opp", "SUPERFLEX1": "opp-flex"},
        opponent_eligible_positions={"opp": ["QB"], "opp-flex": ["WR"]},
    )
    result = optimize_matchup_lineup(data)
    assert result["starters"][1]["slot"] == "SUPERFLEX1"
    assert result["starters"][1]["player_id"] == "boom"


def test_optimizer_fails_closed_for_unsupported_idp_slots():
    with pytest.raises(ValidationError, match="supported positions"):
        optimize_matchup_lineup(payload(slot_counts={"IDP": 1}))


def test_optimizer_treats_fractional_scoring_roundoff_as_a_tie():
    data = payload()
    data["scenarios"] = [
        {
            "label": "fractional-tie-a",
            "probability": 0.5,
            "player_points": {
                "qb": 0.1, "safe": 0.0, "boom": 0.2, "out": 0.0,
                "bye": 0.0, "played": 0.0, "opp": 0.3, "opp-flex": 0.0,
            },
        },
        {
            "label": "fractional-tie-b",
            "probability": 0.5,
            "player_points": {
                "qb": 0.1, "safe": 0.0, "boom": 0.2, "out": 0.0,
                "bye": 0.0, "played": 0.0, "opp": 0.3, "opp-flex": 0.0,
            },
        },
    ]
    result = optimize_matchup_lineup(data)
    assert result["user_win_probability"] == 0.0
    assert result["tie_probability"] == 1.0
