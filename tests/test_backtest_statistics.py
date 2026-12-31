from dna.backtest_statistics import paired_week_cluster_bootstrap
from dna.blind_backtest import ActualResult


def _forecast(model, week, player, position, points, rank):
    return {
        "player_id": player,
        "position": position,
        "week": week,
        "projected_points": points,
        "rank": rank,
    }


def _fixture():
    ledgers = {
        "dna_position_specialist": [],
        "dna_adaptive": [],
        "dna_meta_ensemble": [],
        "dna_position_champion": [],
    }
    actuals = []
    for week in range(1, 9):
        for index, points in enumerate((20.0, 15.0, 10.0)):
            player = f"rb-{week}-{index}"
            actuals.append(
                ActualResult(player, "RB", week, points, f"2026-09-{week + 10:02d}T23:00:00Z", "final")
            )
            ledgers["dna_position_specialist"].append(
                _forecast("specialist", week, player, "RB", points + 2.0, 3 - index)
            )
            ledgers["dna_adaptive"].append(
                _forecast("adaptive", week, player, "RB", points + 1.0, index + 1)
            )
            ledgers["dna_meta_ensemble"].append(
                _forecast("meta", week, player, "RB", points + 3.0, index + 1)
            )
            ledgers["dna_position_champion"].append(
                _forecast("champion", week, player, "RB", points + 2.0, 3 - index)
            )
    return ledgers, actuals


def test_week_cluster_bootstrap_reports_paired_position_and_flex_deltas():
    ledgers, actuals = _fixture()
    report = paired_week_cluster_bootstrap(
        ledgers, actuals,
        candidate_models=("dna_adaptive",),
        positions=("RB", "FLEX"),
        top_k=2,
        bootstrap_samples=500,
        min_weeks=8,
    )
    rb = report["comparisons"]["RB"]["dna_adaptive"]
    assert rb["status"] == "paired_week_cluster_bootstrap_evaluated"
    assert rb["evaluated_week_count"] == 8
    assert rb["mae_delta_candidate_minus_baseline"] == -1.0
    assert rb["mae_delta_95_ci"] == [-1.0, -1.0]
    assert rb["probability_candidate_lower_mae"] == 1.0
    assert rb["resampling_unit"] == "whole_week"


def test_bootstrap_uses_only_the_intersection_of_player_cohorts():
    ledgers, actuals = _fixture()
    for week in range(1, 9):
        ledgers["dna_position_specialist"].append(
            _forecast("specialist", week, f"baseline-only-{week}", "RB", 0.0, 1)
        )
        actuals.append(
            ActualResult(f"baseline-only-{week}", "RB", week, 100.0,
                         f"2026-09-{week + 10:02d}T23:00:00Z", "final")
        )
    report = paired_week_cluster_bootstrap(
        ledgers, actuals, candidate_models=("dna_adaptive",),
        positions=("RB",), top_k=2, bootstrap_samples=500, min_weeks=8,
    )
    assert report["comparisons"]["RB"]["dna_adaptive"]["common_player_counts"] == {
        str(week): 3 for week in range(1, 9)
    }
    assert report["comparisons"]["RB"]["dna_adaptive"]["mae_delta_candidate_minus_baseline"] == -1.0


def test_bootstrap_is_deterministic_and_refuses_too_few_weeks():
    ledgers, actuals = _fixture()
    first = paired_week_cluster_bootstrap(
        ledgers, actuals, candidate_models=("dna_adaptive",),
        positions=("RB",), top_k=2, bootstrap_samples=500, min_weeks=8,
    )
    second = paired_week_cluster_bootstrap(
        ledgers, actuals, candidate_models=("dna_adaptive",),
        positions=("RB",), top_k=2, bootstrap_samples=500, min_weeks=8,
    )
    assert first == second
    limited = paired_week_cluster_bootstrap(
        ledgers, actuals, candidate_models=("dna_adaptive",),
        positions=("RB",), top_k=2, bootstrap_samples=500, min_weeks=9,
    )
    assert limited["comparisons"]["RB"]["dna_adaptive"]["status"] == "insufficient_weekly_holdout"
