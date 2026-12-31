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
    assert choices["2:RB"]["point_model"] == "dna_adaptive"
    assert choices["2:RB"]["ranking_model"] == "dna_adaptive"
    week_two = [row for row in ledger if row["week"] == 2]
    assert len(week_two) == 25
    assert all(row["model_version"] == "dna-position-champion-v1" for row in week_two)


def test_champion_requires_every_model_to_clear_point_and_rank_sample_gates():
    ledgers = {model: [] for model in BASE_MODELS}
    actuals = []
    players = [f"rb-{i}" for i in range(10)]
    for week in (1, 2, 3, 4):
        for i, player in enumerate(players):
            actuals.append(
                ActualResult(player, "RB", week, float(20 - i),
                             f"2026-09-{12 + week:02d}T01:00:00Z", "final")
            )
            for model in BASE_MODELS:
                # One candidate model is missing a full prior slate.
                if model == "preseason_only" and week == 4:
                    continue
                ledgers[model].append(_row(model, week, player, float(20 - i), rank=i + 1))
    for model in BASE_MODELS:
        for i, player in enumerate(players):
            ledgers[model].append(_row(model, 5, player, 10.0, rank=i + 1))
    _, choices = build_position_champion_ledger(
        ledgers, actuals,
        [{"week": week, "issued_at": ("2026-09-20T00:00:00Z" if week == 5 else f"2026-09-{10 + week:02d}T00:00:00Z")}
         for week in (1, 2, 3, 4, 5)],
        min_point_samples=40, min_rank_weeks=4,
    )
    assert choices["5:RB"]["point_model"] == "dna_position_specialist"
    assert choices["5:RB"]["ranking_model"] == "dna_adaptive"


def test_meta_ensemble_specialist_ranks_are_position_local():
    ledgers = {model: [] for model in BASE_MODELS}
    players = [
        ("rb-a", "RB", 10.0, 3),
        ("rb-b", "RB", 9.0, 1),
        ("rb-c", "RB", 8.0, 2),
    ]
    players += [(f"qb-{i}", "QB", 9.9 - i * 0.1, 1) for i in range(8)]
    for model in BASE_MODELS:
        for player, position, points, adaptive_rank in players:
            rank = adaptive_rank if model == "dna_adaptive" else 1
            specialist_points = points
            if model == "dna_position_specialist":
                specialist_points = points
            ledgers[model].append({
                **_row(model, 1, player, specialist_points, rank=rank),
                "position": position,
            })
    ledger, _ = build_meta_ensemble_ledger(
        ledgers, [], [{"week": 1, "issued_at": "2026-09-10T12:00:00Z"}],
        min_samples=20,
    )
    rb = {row["player_id"]: row["rank"] for row in ledger if row["position"] == "RB"}
    # The adaptive model's first-ranked RB remains ahead once the specialist
    # signal is ranked within RB rather than against unrelated QB projections.
    assert rb["rb-b"] == 1
    assert rb["rb-a"] > rb["rb-b"]


def test_champion_intervals_calibrate_from_prior_errors_only():
    ledgers = {model: [] for model in BASE_MODELS}
    actuals = []
    for index in range(40):
        player = f"p-{index}"
        actuals.append(
            ActualResult(player, "RB", 1, 11.0 + index,
                         "2026-09-12T01:00:00Z", "final")
        )
        for model in BASE_MODELS:
            ledgers[model].append(_row(model, 1, player, 10.0, rank=index + 1))
            ledgers[model].append({
                **_row(model, 2, player, 20.0, rank=index + 1),
                "lower_points": 15.0,
                "upper_points": 25.0,
            })
    ledger, choices = build_position_champion_ledger(
        ledgers, actuals,
        [{"week": 1, "issued_at": "2026-09-11T00:00:00Z"},
         {"week": 2, "issued_at": "2026-09-13T00:00:00Z"}],
        min_point_samples=20, min_rank_weeks=1, min_interval_samples=30,
        interval_coverage=0.80,
    )
    week_two = [row for row in ledger if row["week"] == 2]
    assert choices["2:RB"]["interval_model"] == "dna_adaptive"
    assert choices["2:RB"]["interval_coverage_target"] == 0.80
    assert all(row["interval_calibration"] == "walk_forward_abs_error_80%" for row in week_two)
    assert all(row["lower_points"] == -13.0 for row in week_two)
    assert all(row["upper_points"] == 53.0 for row in week_two)


def test_champion_intervals_fall_back_when_prior_error_sample_is_small():
    ledgers = {model: [] for model in BASE_MODELS}
    actuals = []
    for index in range(10):
        player = f"p-{index}"
        actuals.append(
            ActualResult(player, "RB", 1, 12.0,
                         "2026-09-12T01:00:00Z", "final")
        )
        for model in BASE_MODELS:
            ledgers[model].append(_row(model, 1, player, 10.0, rank=index + 1))
            ledgers[model].append(_row(model, 2, player, 20.0, rank=index + 1))
    ledger, choices = build_position_champion_ledger(
        ledgers, actuals,
        [{"week": 1, "issued_at": "2026-09-11T00:00:00Z"},
         {"week": 2, "issued_at": "2026-09-13T00:00:00Z"}],
        min_point_samples=5, min_rank_weeks=1, min_interval_samples=30,
    )
    week_two = [row for row in ledger if row["week"] == 2]
    assert choices["2:RB"]["interval_coverage_target"] is None
    assert all(row["interval_calibration"] == "uncalibrated_fallback" for row in week_two)
    assert all(row["lower_points"] == 18.0 for row in week_two)
    assert all(row["upper_points"] == 22.0 for row in week_two)


def test_meta_ensemble_intervals_use_only_finalized_prior_ensemble_errors():
    ledgers = {model: [] for model in BASE_MODELS}
    actuals = []
    for index in range(40):
        player = f"p-{index}"
        error = float(index + 1)
        actuals.append(
            ActualResult(
                player, "RB", 1, 10.0 + error,
                "2026-09-12T01:00:00Z", "final",
            )
        )
        for model in BASE_MODELS:
            ledgers[model].append(_row(model, 1, player, 10.0, rank=index + 1))
            ledgers[model].append(_row(model, 2, player, 20.0, rank=index + 1))
    # Late, provisional and target-week outcomes must not widen the interval.
    actuals.extend([
        ActualResult("late", "RB", 1, 1000.0, "2026-09-14T01:00:00Z", "late"),
        ActualResult("provisional", "RB", 1, 1000.0, "2026-09-12T01:00:00Z", "provisional", False),
        ActualResult("p-0", "RB", 2, 1000.0, "2026-09-12T01:00:00Z", "future"),
    ])
    ledger, _ = build_meta_ensemble_ledger(
        ledgers, actuals,
        [
            {"week": 1, "issued_at": "2026-09-11T00:00:00Z"},
            {"week": 2, "issued_at": "2026-09-13T00:00:00Z"},
        ],
        min_samples=20, min_interval_samples=30, interval_coverage=0.80,
    )
    week_two = [row for row in ledger if row["week"] == 2]
    assert len(week_two) == 40
    assert all(row["interval_calibration"] == "walk_forward_split_conformal_80%" for row in week_two)
    assert all(row["interval_sample_count"] == 40 for row in week_two)
    # ceil((n + 1) * 0.80) = 33; the conformal radius is the 33rd prior error.
    assert all(row["lower_points"] == -13.0 for row in week_two)
    assert all(row["upper_points"] == 53.0 for row in week_two)


def test_meta_ensemble_intervals_fall_back_until_prior_sample_gate_is_met():
    ledgers = {model: [] for model in BASE_MODELS}
    actuals = []
    for index in range(10):
        player = f"p-{index}"
        actuals.append(
            ActualResult(player, "RB", 1, 12.0, "2026-09-12T01:00:00Z", "final")
        )
        for model in BASE_MODELS:
            ledgers[model].append(_row(model, 1, player, 10.0, rank=index + 1))
            ledgers[model].append(_row(model, 2, player, 20.0, rank=index + 1))
    ledger, _ = build_meta_ensemble_ledger(
        ledgers, actuals,
        [
            {"week": 1, "issued_at": "2026-09-11T00:00:00Z"},
            {"week": 2, "issued_at": "2026-09-13T00:00:00Z"},
        ],
        min_samples=20, min_interval_samples=30,
    )
    week_two = [row for row in ledger if row["week"] == 2]
    assert all(row["interval_calibration"] == "uncalibrated_model_interval_fallback" for row in week_two)
    assert all(row["interval_sample_count"] == 10 for row in week_two)
    assert all(row["lower_points"] == 18.0 for row in week_two)
    assert all(row["upper_points"] == 22.0 for row in week_two)



def test_specialist_conformal_intervals_calibrate_without_changing_point_predictions():
    from dna.position_meta_ensemble import build_specialist_conformal_ledger

    specialist = []
    actuals = []
    for index in range(40):
        player = f"prior-{index}"
        specialist.append({
            **_row("dna_position_specialist", 1, player, 10.0),
            "model_version": "dna-position-specialist-v1",
            "prediction_key": f"1:RB:{player}:dna-position-specialist-v1",
            "locked": True,
        })
        actuals.append(
            ActualResult(player, "RB", 1, 11.0 + index,
                         "2026-09-12T01:00:00Z", "final")
        )
    specialist.append({
        **_row("dna_position_specialist", 2, "target", 20.0),
        "model_version": "dna-position-specialist-v1",
        "prediction_key": "2:RB:target:dna-position-specialist-v1",
        "locked": True,
    })
    actuals.extend([
        ActualResult("target", "RB", 2, 1000.0, "2026-09-12T01:00:00Z", "future"),
        ActualResult("late", "RB", 1, 1000.0, "2026-09-14T01:00:00Z", "late-final"),
        ActualResult("provisional", "RB", 1, 1000.0, "2026-09-12T01:00:00Z", "provisional", False),
    ])
    ledger = build_specialist_conformal_ledger(
        specialist, actuals,
        [
            {"week": 1, "issued_at": "2026-09-11T00:00:00Z"},
            {"week": 2, "issued_at": "2026-09-13T00:00:00Z"},
        ],
        min_interval_samples=30, interval_coverage=0.80,
    )
    target = next(row for row in ledger if row["week"] == 2)
    assert target["projected_points"] == 20.0
    assert target["lower_points"] == -13.0
    assert target["upper_points"] == 53.0
    assert target["interval_sample_count"] == 40
    assert target["interval_calibration"] == "specialist_split_conformal_80%"
    assert target["model_version"] == "dna-position-specialist-conformal-v1"


def test_specialist_conformal_intervals_fall_back_before_sample_gate():
    from dna.position_meta_ensemble import build_specialist_conformal_ledger

    specialist = [
        {**_row("dna_position_specialist", 1, "prior", 10.0),
         "lower_points": 8.0, "upper_points": 12.0},
        {**_row("dna_position_specialist", 2, "target", 20.0),
         "lower_points": 18.0, "upper_points": 22.0},
    ]
    actuals = [
        ActualResult("prior", "RB", 1, 12.0, "2026-09-12T01:00:00Z", "final")
    ]
    ledger = build_specialist_conformal_ledger(
        specialist, actuals,
        [
            {"week": 1, "issued_at": "2026-09-11T00:00:00Z"},
            {"week": 2, "issued_at": "2026-09-13T00:00:00Z"},
        ],
        min_interval_samples=30,
    )
    target = next(row for row in ledger if row["week"] == 2)
    assert target["projected_points"] == 20.0
    assert target["lower_points"] == 18.0
    assert target["upper_points"] == 22.0
    assert target["interval_sample_count"] == 1
    assert target["interval_calibration"] == "uncalibrated_specialist_fallback"
