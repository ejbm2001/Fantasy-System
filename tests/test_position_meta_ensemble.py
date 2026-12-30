from dna.blind_backtest import ActualResult
from dna.position_meta_ensemble import (
    BASE_MODELS,
    build_meta_ensemble_ledger,
    build_position_champion_ledger,
    walk_forward_model_weights,
)


def _row(model, week, player, points, rank=1):
    return {
        "player_id": player,
        "position": "RB",
        "name": player,
        "week": week,
        "projected_points": points,
        "lower_points": points - 2,
        "upper_points": points + 2,
        "issued_at": f"2026-09-{10 + week:02d}T12:00:00Z",
        "model_version": model,
        "scoring_format": "PPR",
        "source_snapshot": "sha256:test",
        "rank": rank,
    }


def test_position_weights_are_equal_until_minimum_prior_history_is_met():
    ledgers = {model: [_row(model, 1, "p1", 10)] for model in BASE_MODELS}
    results = [ActualResult("p1", "RB", 1, 12, "2026-09-12T01:00:00Z", "final")]
    weights = walk_forward_model_weights(
        ledgers, results, position="RB", target_week=2,
        as_of="2026-09-13T00:00:00Z", min_samples=2,
    )
    assert set(weights) == set(BASE_MODELS)
    assert all(value == 1 / len(BASE_MODELS) for value in weights.values())


def test_position_weights_reward_lower_prior_error_without_overconcentration():
    ledgers = {
        model: [_row(model, 1, f"p{i}", 12 if model == "dna_adaptive" else 2)
                for i in range(25)]
        for model in BASE_MODELS
    }
    results = [
        ActualResult(f"p{i}", "RB", 1, 12, "2026-09-12T01:00:00Z", "final")
        for i in range(25)
    ]
    weights = walk_forward_model_weights(
        ledgers, results, position="RB", target_week=2,
        as_of="2026-09-13T00:00:00Z", min_samples=20,
    )
    assert weights["dna_adaptive"] > weights["preseason_only"]
    assert abs(sum(weights.values()) - 1.0) < 1e-9
    assert max(weights.values()) < 0.6


def test_future_and_unfinalized_results_cannot_change_weights():
    ledgers = {
        model: [_row(model, 1, "p1", 12 if model == "dna_adaptive" else 0)]
        for model in BASE_MODELS
    }
    results = [
        ActualResult("p1", "RB", 1, 12, "2026-09-20T01:00:00Z", "late-final"),
        ActualResult("p1", "RB", 2, 0, "2026-09-12T01:00:00Z", "future-week"),
        ActualResult("p1", "RB", 1, 12, "2026-09-12T01:00:00Z", "provisional", False),
    ]
    weights = walk_forward_model_weights(
        ledgers, results, position="RB", target_week=2,
        as_of="2026-09-13T00:00:00Z", min_samples=1,
    )
    assert all(value == 1 / len(BASE_MODELS) for value in weights.values())


def test_meta_ensemble_locks_predictions_for_every_position_and_week():
    positions = ("QB", "RB", "WR", "TE", "K", "DEF")
    ledgers = {model: [] for model in BASE_MODELS}
    for model in BASE_MODELS:
        for index, position in enumerate(positions):
            ledgers[model].append({
                **_row(model, 1, f"{position}-1", 10 + index),
                "position": position,
            })
    weeks = [{"week": 1, "issued_at": "2026-09-10T12:00:00Z"}]
    ledger, weights = build_meta_ensemble_ledger(
        ledgers, [], weeks, min_samples=20,
    )
    assert len(ledger) == len(positions)
    assert {row["position"] for row in ledger} == set(positions)
    assert all(row["locked"] for row in ledger)
    assert all(row["model_version"] == "dna-position-meta-ensemble-v1" for row in ledger)
    assert set(weights) == {f"1:{position}" for position in positions}


def test_point_and_ranking_champions_are_selected_from_prior_weeks_only():
    ledgers = {model: [] for model in BASE_MODELS}
    actuals = []
    for index in range(25):
        player = f"rb-{index}"
        actual_points = 30.0 - index
        actuals.append(
            ActualResult(player, "RB", 1, actual_points, "2026-09-12T01:00:00Z", "final")
        )
        # Adaptive is the only point-accurate model. All rank fields reproduce
        # the actual order, so ties resolve to the lower-error adaptive model.
        for model in BASE_MODELS:
            error = 0.0 if model == "dna_adaptive" else 5.0
            ledgers[model].append(
                _row(model, 1, player, actual_points + error, rank=index + 1)
            )
            ledgers[model].append(
                _row(model, 2, player, actual_points + error, rank=index + 1)
            )
    # Target-week actuals are deliberately present but must never enter selection.
    actuals.extend(
        ActualResult(f"rb-{i}", "RB", 2, 999.0, "2026-09-12T01:00:00Z", "future")
        for i in range(25)
    )
    ledger, choices = build_position_champion_ledger(
        ledgers, actuals,
        [{"week": 1, "issued_at": "2026-09-11T00:00:00Z"},
         {"week": 2, "issued_at": "2026-09-13T00:00:00Z"}],
        min_point_samples=20, min_rank_weeks=1,
    )
    assert choices["2:RB"] == {
        "point_model": "dna_adaptive",
        "ranking_model": "dna_adaptive",
    }
    week_two = [row for row in ledger if row["week"] == 2]
    assert len(week_two) == 25
    assert all(row["model_version"] == "dna-position-champion-v1" for row in week_two)
