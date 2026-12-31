from datetime import UTC, datetime, timedelta

import pytest

from app.services.matchup_scenarios import (
    MODEL_VERSION,
    MatchupScenarioInput,
    analyze_matchup_scenarios,
)

NOW = datetime(2026, 12, 17, 20, 0, tzinfo=UTC)


def assignment(player_id):
    return {"player_id": player_id, "eligible_slots": ["QB"], "eligibility_verified": True}


def payload(**changes):
    value = {
        "league_id": "league-a",
        "league_configuration_hash": "a" * 64,
        "league_truth_verified": True,
        "scoring_format": "ppr",
        "slot_counts": {"QB": 1},
        "user_lineup": {"QB": [assignment("u-qb")]},
        "opponent_lineup": {"QB": [assignment("o-qb")]},
        "scenarios": [
            {"label": "user-ahead", "probability": 0.6,
             "player_points": {"u-qb": 25.0, "o-qb": 20.0}},
            {"label": "opponent-ahead", "probability": 0.4,
             "player_points": {"u-qb": 15.0, "o-qb": 21.0}},
        ],
        "issued_at": NOW - timedelta(minutes=5),
        "lock_at": NOW + timedelta(hours=1),
        "event_cutoff_at": NOW + timedelta(hours=4),
    }
    value.update(changes)
    return value


def test_joint_scenarios_produce_full_matchup_win_tie_loss_probabilities():
    result = analyze_matchup_scenarios(payload(), now=NOW)
    assert result["model_version"] == MODEL_VERSION
    assert result["event_type"] == "matchup_win"
    assert result["user_win_probability"] == 0.6
    assert result["opponent_win_probability"] == 0.4
    assert result["tie_probability"] == 0
    assert result["expected_point_margin"] == pytest.approx(0.6)
    assert result["is_calibrated"] is False
    assert result["effective_scenario_sample_size"] == pytest.approx(1.9231)
    low, high = result["user_win_probability_sampling_95ci"]
    assert 0 <= low < result["user_win_probability"] < high <= 1
    assert "Monte Carlo sampling error only" in result["sampling_interval_scope"]


def test_ties_are_reported_separately_not_as_wins():
    data = payload(scenarios=[
        {"label": "tie", "probability": 0.25, "player_points": {"u-qb": 20, "o-qb": 20}},
        {"label": "win", "probability": 0.75, "player_points": {"u-qb": 24, "o-qb": 20}},
    ])
    result = analyze_matchup_scenarios(data, now=NOW)
    assert result["user_win_probability"] == 0.75
    assert result["tie_probability"] == 0.25
    assert result["opponent_win_probability"] == 0


@pytest.mark.parametrize(("changes", "message"), [
    ({"league_truth_verified": False}, "verified league truth"),
    ({"opponent_lineup": {"QB": [assignment("u-qb")]}}, "multiple slots or both sides"),
    ({"user_lineup": {"QB": [{"player_id": "u-qb", "eligible_slots": ["RB"], "eligibility_verified": True}]}}, "not eligible"),
    ({"user_lineup": {"QB": [{"player_id": "u-qb", "eligible_slots": ["QB"], "eligibility_verified": False}]}}, "unverified player eligibility"),
    ({"user_lineup": {"QB": []}}, "incomplete or overfilled"),
    ({"slot_counts": {"QB": 2}}, "incomplete or overfilled"),
])
def test_invalid_or_incomplete_matchups_fail_closed(changes, message):
    with pytest.raises(ValueError, match=message):
        MatchupScenarioInput.model_validate(payload(**changes))


def test_every_joint_scenario_must_cover_exactly_both_complete_lineups():
    data = payload(scenarios=[
        {"label": "a", "probability": 0.5, "player_points": {"u-qb": 20}},
        {"label": "b", "probability": 0.5, "player_points": {"u-qb": 10, "o-qb": 20}},
    ])
    with pytest.raises(ValueError, match="exactly every player"):
        MatchupScenarioInput.model_validate(data)


def test_scenario_probabilities_must_sum_to_one():
    data = payload(scenarios=[
        {"label": "a", "probability": 0.4, "player_points": {"u-qb": 20, "o-qb": 10}},
        {"label": "b", "probability": 0.4, "player_points": {"u-qb": 10, "o-qb": 20}},
    ])
    with pytest.raises(ValueError, match="probabilities must sum"):
        MatchupScenarioInput.model_validate(data)


def test_matchup_must_be_issued_before_lineup_lock():
    with pytest.raises(ValueError, match="before lineup lock"):
        MatchupScenarioInput.model_validate(payload(issued_at=NOW + timedelta(hours=2)))



@pytest.mark.parametrize(
    ("slot_counts", "message"),
    [
        ({"QB": True}, "nonnegative integers"),
        ({"QB": 1, " qb ": 1}, "unique after normalization"),
        ({" ": 1}, "nonblank and unique"),
    ],
)
def test_slot_configuration_rejects_boolean_or_ambiguous_slot_counts(slot_counts, message):
    with pytest.raises(ValueError, match=message):
        MatchupScenarioInput.model_validate(payload(slot_counts=slot_counts))


def test_lineup_rejects_duplicate_slot_names_after_normalization():
    data = payload(user_lineup={"QB": [assignment("u-qb")], " qb ": [assignment("u-qb-2")]})
    with pytest.raises(ValueError, match="unique after normalization"):
        MatchupScenarioInput.model_validate(data)


def test_player_ids_are_trimmed_before_duplicate_detection():
    data = payload(
        user_lineup={"QB": [assignment(" u-qb ")]},
        opponent_lineup={"QB": [assignment("u-qb")]},
    )
    with pytest.raises(ValueError, match="multiple slots or both sides"):
        MatchupScenarioInput.model_validate(data)


def test_scenario_probabilities_within_tolerance_are_normalized_before_scoring():
    data = payload(scenarios=[
        {"label": "win", "probability": 0.5000002,
         "player_points": {"u-qb": 25.0, "o-qb": 20.0}},
        {"label": "loss", "probability": 0.5000002,
         "player_points": {"u-qb": 15.0, "o-qb": 21.0}},
    ])
    result = analyze_matchup_scenarios(data, now=NOW)
    assert result["user_win_probability"] == 0.5
    assert result["opponent_win_probability"] == 0.5
    assert sum(row["probability"] for row in result["scenario_results"]) == pytest.approx(1.0)
    assert result["effective_scenario_sample_size"] == pytest.approx(2.0)



def test_negative_fantasy_outcomes_are_valid_and_scored():
    data = payload(scenarios=[
        {"label": "turnover-loss", "probability": 0.5,
         "player_points": {"u-qb": -4.0, "o-qb": 2.0}},
        {"label": "bounce-back", "probability": 0.5,
         "player_points": {"u-qb": 20.0, "o-qb": 10.0}},
    ])
    result = analyze_matchup_scenarios(data, now=NOW)
    assert result["user_win_probability"] == 0.5
    assert result["opponent_win_probability"] == 0.5
    assert result["expected_point_margin"] == 2.0


def test_non_finite_fantasy_outcomes_are_still_rejected():
    data = payload(scenarios=[
        {"label": "invalid", "probability": 0.5,
         "player_points": {"u-qb": float("nan"), "o-qb": 10.0}},
        {"label": "valid", "probability": 0.5,
         "player_points": {"u-qb": 20.0, "o-qb": 10.0}},
    ])
    with pytest.raises(ValueError, match="finite and keyed by player"):
        MatchupScenarioInput.model_validate(data)
