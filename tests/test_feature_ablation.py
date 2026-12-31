from dna.blind_backtest import ActualResult
from dna.feature_ablation import evaluate_feature_ablation

def _fixture():
    baseline, candidate, actuals, week_to_season = [], [], [], {}
    for season in (2024, 2025):
        for week in range(1, 9):
            key = season * 100 + week
            week_to_season[key] = season
            for index, points in enumerate((20.0, 15.0, 10.0)):
                player = f"{season}-{week}-rb-{index}"
                actuals.append(ActualResult(player, "RB", key, points,
                    f"{season}-09-{week + 10:02d}T23:00:00+00:00", "fixture"))
                baseline.append({"player_id": player, "position": "RB", "week": key,
                    "projected_points": points + 2.0, "rank": index + 1})
                candidate.append({"player_id": player, "position": "RB", "week": key,
                    "projected_points": points + 1.0, "rank": index + 1})
    return baseline, candidate, actuals, week_to_season

def test_feature_ablation_requires_temporal_holdouts_and_joint_improvement():
    baseline, candidate, actuals, mapping = _fixture()
    result = evaluate_feature_ablation(baseline, candidate, actuals,
        week_to_season=mapping, positions=("RB",), top_k=2,
        bootstrap_samples=500, min_weeks=16, min_seasons=2)
    rb = result["positions"]["RB"]
    assert rb["status"] == "promotion_candidate_pass"
    assert rb["evaluated_seasons"] == [2024, 2025]
    assert rb["mae_improvement_confirmed"] is True
    assert rb["ranking_non_regression_confirmed"] is True
    assert result["overall_promotion_eligible"] is True

def test_feature_ablation_holds_when_only_one_season_is_available():
    baseline, candidate, actuals, mapping = _fixture()
    keep = {week for week, season in mapping.items() if season == 2025}
    result = evaluate_feature_ablation(
        [row for row in baseline if row["week"] in keep],
        [row for row in candidate if row["week"] in keep],
        [row for row in actuals if row.week in keep],
        week_to_season={week: 2025 for week in keep},
        positions=("RB",), top_k=2, bootstrap_samples=500, min_weeks=8, min_seasons=2)
    assert result["positions"]["RB"]["status"] == "hold_insufficient_temporal_evidence"
    assert result["overall_promotion_eligible"] is False

def test_feature_ablation_holds_when_ranking_regresses():
    baseline, candidate, actuals, mapping = _fixture()
    by_week = {}
    for row in candidate:
        by_week.setdefault(row["week"], []).append(row)
    for rows in by_week.values():
        for row in rows:
            row["rank"] = 4 - row["rank"]
    result = evaluate_feature_ablation(baseline, candidate, actuals,
        week_to_season=mapping, positions=("RB",), top_k=2,
        bootstrap_samples=500, min_weeks=16, min_seasons=2)
    assert result["positions"]["RB"]["mae_improvement_confirmed"] is True
    assert result["positions"]["RB"]["ranking_non_regression_confirmed"] is False
    assert result["overall_promotion_eligible"] is False
