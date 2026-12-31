from scripts.run_five_year_backtest import combine_years


def test_five_year_pool_uses_disjoint_season_week_keys_and_keeps_yearly_comparisons():
    model_names = (
        "preseason_only", "rolling_mean", "dna_adaptive",
        "dna_calibrated", "dna_position_specialist",
        "dna_position_champion", "dna_meta_ensemble", "dna_position_specialist_conformal",
    )
    reports = []
    for season, base_mae, challenger_mae in ((2021, 11.0, 10.0), (2022, 10.0, 11.0)):
        ledgers = {}
        for model in model_names:
            value = base_mae if model == "preseason_only" else challenger_mae
            ledgers[model] = [{
                "player_id": "same-player", "position": "RB", "week": 1,
                "projected_points": value, "lower_points": value - 2,
                "upper_points": value + 2, "rank": 1,
            }]
        annual_delta = -1.0 if season == 2021 else 1.0
        comparisons = {
            model: {"RB": {"mae_delta": annual_delta}}
            for model in model_names if model != "preseason_only"
        }
        reports.append({
            "season": season, "ledgers": ledgers,
            "comparison_vs_preseason": comparisons,
            "_actual_results": [{
                "player_id": "same-player", "position": "RB", "week": 1,
                "actual_points": 10.0, "finalized_at": f"{season}-09-10T20:00:00Z",
                "source": "fixture", "final": True,
            }],
        })
    result = combine_years(reports)
    scorecards = result["pooled_five_year_scorecards"]
    assert scorecards["preseason_only"]["RB"]["n"] == 2
    assert scorecards["dna_adaptive"]["RB"]["n"] == 2
    assert scorecards["dna_position_champion"]["RB"]["n"] == 2
    assert scorecards["dna_meta_ensemble"]["RB"]["n"] == 2
    assert scorecards["dna_position_specialist_conformal"]["RB"]["n"] == 2
    assert result["year_to_year_consistency"]["RB"]["dna_adaptive"] == {
        "seasons_with_lower_mae_than_preseason": 1,
        "seasons_tested": 2,
        "mean_annual_mae_delta": 0.0,
    }


def test_year_to_year_metrics_do_not_count_missing_baseline_samples():
    reports = [{
        "season": 2021,
        "ledgers": {
            "preseason_only": [],
            "rolling_mean": [],
            "dna_adaptive": [],
            "dna_calibrated": [],
            "dna_position_specialist": [],
            "dna_position_champion": [],
            "dna_meta_ensemble": [],
            "dna_position_specialist_conformal": [],
        },
        "_actual_results": [],
    }]
    result = combine_years(reports)
    assert result["year_to_year_consistency"]["QB"]["dna_adaptive"] == {
        "seasons_with_lower_mae_than_preseason": 0,
        "seasons_tested": 0,
        "mean_annual_mae_delta": None,
    }
