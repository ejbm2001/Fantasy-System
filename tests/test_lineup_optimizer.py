from __future__ import annotations

import pytest

from dna.lineup_optimizer import LineupOptimizationInput, optimize_legal_lineup


HASH = "a" * 64


def player(pid, pos, points, status="active"):
    return {
        "player_id": pid, "name": pid, "eligible_positions": pos,
        "projected_points": points, "availability_status": status,
        "availability_verified": True,
    }


def payload(players, slots, **kwargs):
    return {
        "league_id": "league-1", "team_id": "team-1",
        "scoring_configuration_hash": HASH, "as_of": "2026-12-31T12:00:00Z",
        "players": players, "slot_counts": slots, **kwargs,
    }


def test_optimizer_fills_legal_slots_and_uses_flex_for_best_cross_position_value():
    data = payload([
        player("qb", ["QB"], 20),
        player("rb1", ["RB"], 12), player("rb2", ["RB"], 10),
        player("wr1", ["WR"], 15), player("wr2", ["WR"], 11),
        player("te", ["TE"], 8), player("flex-wr", ["WR"], 14),
        player("flex-te", ["TE"], 13), player("k", ["K"], 7),
        player("def", ["DEF"], 6),
    ], {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "K": 1, "DEF": 1})
    result = optimize_legal_lineup(data)
    assigned = {row["slot"]: row["player_id"] for row in result["starters"]}
    # WR1/WR2/FLEX are interchangeable WR-eligible slots; assert the
    # globally optimal player set rather than depending on tie-break ordering.
    assert {assigned["WR1"], assigned["WR2"], assigned["FLEX1"]} == {"wr1", "wr2", "flex-wr"}
    assert assigned["TE1"] == "flex-te"
    assert result["projected_starter_points"] == 108
    assert len(set(assigned.values())) == 9
    assert result["starter_count"] == 9
    assert result["is_matchup_win_probability_optimized"] is False


def test_locked_slot_assignment_is_preserved():
    data = payload([
        player("qb", ["QB"], 20),
        player("rb1", ["RB"], 15), player("rb2", ["RB"], 10),
    ], {"QB": 1, "RB": 2},
       current_lineup={"QB1": "qb", "RB1": "rb2"},
       locked_slots=["RB1"])
    result = optimize_legal_lineup(data)
    assigned = {row["slot"]: row["player_id"] for row in result["starters"]}
    assert assigned["RB1"] == "rb2"
    assert assigned["RB2"] == "rb1"


def test_out_and_bye_players_are_not_started():
    data = payload([
        player("qb", ["QB"], 20),
        player("out-rb", ["RB"], 30, "out"),
        player("bye-rb", ["RB"], 25, "bye"),
        player("active-rb", ["RB"], 10),
    ], {"QB": 1, "RB": 1})
    result = optimize_legal_lineup(data)
    assert {row["player_id"] for row in result["starters"]} == {"qb", "active-rb"}


def test_ineligible_roster_cannot_fill_slot():
    data = payload([player("qb", ["QB"], 20)], {"RB": 1})
    with pytest.raises(ValueError, match="no legal player assignment"):
        optimize_legal_lineup(data)


def test_unverified_availability_fails_closed():
    data = payload([player("qb", ["QB"], 20)], {"QB": 1})
    data["players"][0]["availability_verified"] = False
    with pytest.raises(ValueError, match="availability must be verified"):
        LineupOptimizationInput.model_validate(data)


def test_duplicate_player_ids_are_rejected():
    data = payload([player("same", ["QB"], 20), player("same", ["RB"], 10)], {"QB": 1})
    with pytest.raises(ValueError, match="unique"):
        LineupOptimizationInput.model_validate(data)


def test_locked_player_must_be_on_roster_and_slot_eligible():
    data = payload([player("rb", ["RB"], 10)], {"QB": 1},
       current_lineup={"QB1": "rb"}, locked_slots=["QB1"])
    with pytest.raises(ValueError, match="ineligible"):
        LineupOptimizationInput.model_validate(data)
