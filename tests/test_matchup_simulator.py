from __future__ import annotations

import copy

import pytest

from dna.matchup_simulator import MODEL_VERSION, simulate_matchup_decisions


HASH = "a" * 64


def dist(mean, stddev=0.0, **kwargs):
    return {
        "mean": mean, "stddev": stddev,
        "forecast_verified": True, "availability_verified": True,
        **kwargs,
    }


def payload():
    return {
        "evidence_status": "verified",
        "as_of": "2026-12-31T12:00:00Z",
        "scoring_configuration_hash": HASH,
        "iterations": 4000,
        "seed": 42,
        "own_lineups": [
            {"QB": "qb-a", "RB": "rb-a"},
            {"QB": "qb-b", "RB": "rb-b"},
        ],
        "opponent_lineups": [
            {"QB": "opp-qb", "RB": "opp-rb"},
        ],
        "player_distributions": {
            "qb-a": dist(20), "rb-a": dist(10),
            "qb-b": dist(15), "rb-b": dist(10),
            "opp-qb": dist(18), "opp-rb": dist(10),
        },
    }


def test_matchup_simulator_selects_highest_win_probability_lineup():
    result = simulate_matchup_decisions(payload())
    assert result["model_version"] == MODEL_VERSION
    assert result["objective"] == "maximize_matchup_win_probability"
    assert result["recommended_lineup_index"] == 0
    assert result["candidate_results"][0]["win_probability"] == 1.0
    assert result["candidate_results"][1]["win_probability"] == 0.0
    assert result["is_production_validated"] is False


def test_matchup_simulator_is_reproducible_for_same_seed():
    first = simulate_matchup_decisions(payload())
    second = simulate_matchup_decisions(payload())
    assert first == second


def test_matchup_simulator_can_choose_lower_expected_points_for_higher_win_odds():
    data = payload()
    data["own_lineups"] = [
        {"QB": "safe-qb", "RB": "safe-rb"},
        {"QB": "boom-qb", "RB": "boom-rb"},
    ]
    data["opponent_lineups"] = [{"QB": "opp-qb", "RB": "opp-rb"}]
    data["player_distributions"] = {
        "safe-qb": dist(30, 1), "safe-rb": dist(0, 0),
        "boom-qb": dist(25, 15), "boom-rb": dist(0, 0),
        "opp-qb": dist(35, 0), "opp-rb": dist(0, 0),
    }
    result = simulate_matchup_decisions(data)
    rows = {row["lineup_index"]: row for row in result["candidate_results"]}
    assert rows[0]["expected_points"] > rows[1]["expected_points"]
    assert rows[0]["win_probability"] < rows[1]["win_probability"]


def test_matchup_simulator_models_shared_game_correlation():
    data = payload()
    data["own_lineups"] = [{"QB": "qb-a", "RB": "rb-a"}]
    data["player_distributions"]["qb-a"] = dist(
        20, 10, correlation_group="game-a", correlation_loading=0.9
    )
    data["player_distributions"]["rb-a"] = dist(
        10, 8, correlation_group="game-a", correlation_loading=0.9
    )
    result = simulate_matchup_decisions(data)
    assert result["candidate_results"][0]["margin_stddev"] > 0


@pytest.mark.parametrize("mutation, message", [
    (lambda d: d.update(evidence_status="proxy"), "verified evidence"),
    (lambda d: d.update(as_of="2026-12-31T12:00:00"), "timezone"),
    (lambda d: d.update(scoring_configuration_hash="bad"), "SHA-256"),
    (lambda d: d.update(iterations=10), "1000 and 500000"),
    (lambda d: d["player_distributions"]["qb-a"].update(availability_verified=False), "availability"),
    (lambda d: d["own_lineups"][0].update(RB="qb-a"), "more than once"),
])
def test_matchup_simulator_fails_closed(mutation, message):
    data = copy.deepcopy(payload())
    mutation(data)
    with pytest.raises(ValueError, match=message):
        simulate_matchup_decisions(data)


def test_matchup_simulator_requires_every_player_distribution():
    data = payload()
    del data["player_distributions"]["opp-rb"]
    with pytest.raises(ValueError, match="every lineup player"):
        simulate_matchup_decisions(data)


def test_matchup_simulator_rejects_same_player_on_both_teams():
    data = payload()
    data["opponent_lineups"][0]["RB"] = "qb-a"
    with pytest.raises(ValueError, match="both teams"):
        simulate_matchup_decisions(data)


def test_matchup_simulator_rejects_overflowing_opponent_weights():
    data = payload()
    data["opponent_lineups"] = [
        {"QB": "opp-qb", "RB": "opp-rb"},
        {"QB": "opp-qb-2", "RB": "opp-rb-2"},
    ]
    data["opponent_lineup_weights"] = [1e308, 1e308]
    data["player_distributions"].update({
        "opp-qb-2": dist(15), "opp-rb-2": dist(10),
    })
    with pytest.raises(ValueError, match="finite positive sum"):
        simulate_matchup_decisions(data)
