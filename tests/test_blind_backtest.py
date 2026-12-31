import pytest

from dna.blind_backtest import (
    ActualResult,
    FeatureRecord,
    PregameProjection,
    eligible_features,
    generate_adaptive_recommendations,
    generate_ewma_recommendations,
    generate_calibrated_recommendations,
    generate_position_specialist_recommendations,
    generate_simple_recommendations,
    lock_recommendations,
    prior_projection_errors,
    prior_week_history,
    rolling_bias_update,
    score_locked_recommendations,
)

CUTOFF = "2026-09-10T12:00:00Z"
KICKOFF = "2026-09-10T20:00:00Z"


def projection(player_id, position, points, week=1):
    return PregameProjection(
        player_id, position, player_id, week, points, max(0, points - 3),
        points + 3, CUTOFF, "baseline-v1", "PPR", "snapshot-sha256",
    )


def test_week_one_starts_with_zero_current_season_performance():
    rows = [
        FeatureRecord("p1", "RB", "Player", 100, "2026-09-01T10:00:00Z", 2025, 17,
                      "fantasy_points", "nflverse"),
        FeatureRecord("p1", "RB", "Player", 12, "2026-09-01T10:00:00Z", 2026, 1,
                      "fantasy_points", "nflverse"),
    ]
    eligible = eligible_features(rows, season=2026, target_week=1, cutoff=CUTOFF)
    assert [(r.season, r.week) for r in eligible] == [(2025, 17)]


def test_week_n_only_sees_prior_week_results_and_cutoff_known_features():
    rows = [
        FeatureRecord("p1", "WR", "Player", 8, "2026-09-15T10:00:00Z", 2026, 1,
                      "fantasy_points", "nflverse"),
        FeatureRecord("p1", "WR", "Player", 20, "2026-09-22T10:00:00Z", 2026, 2,
                      "fantasy_points", "nflverse"),
        FeatureRecord("p1", "WR", "Player", 5, "2026-09-18T10:00:00Z", 2026, 1,
                      "injury_news", "timestamped-source"),
    ]
    eligible = eligible_features(
        rows, season=2026, target_week=2, cutoff="2026-09-20T12:00:00Z"
    )
    assert [r.feature for r in eligible] == ["fantasy_points", "injury_news"]


def test_late_arriving_data_is_excluded_even_if_its_week_is_prior():
    row = FeatureRecord("p1", "QB", "Player", 22, "2026-09-12T00:00:00Z", 2026, 1,
                        "fantasy_points", "late-feed")
    assert eligible_features([row], season=2026, target_week=2,
                              cutoff="2026-09-11T23:59:00Z") == []


def test_projection_must_be_locked_before_player_kickoff():
    rows = [projection("p1", "QB", 20)]
    with pytest.raises(ValueError, match="late projection"):
        lock_recommendations(
            rows, week=1, kickoff_by_player={"p1": "2026-09-10T12:00:00Z"}
        )


def test_duplicate_projection_is_rejected():
    with pytest.raises(ValueError, match="duplicate"):
        lock_recommendations(
            [projection("p1", "RB", 10), projection("p1", "RB", 11)],
            week=1, kickoff_by_player={"p1": KICKOFF},
        )


def test_locked_forecast_is_immutable_and_scored_only_after_final_result():
    locked = lock_recommendations(
        [projection("p1", "RB", 15)], week=1, kickoff_by_player={"p1": KICKOFF}
    )
    with pytest.raises(TypeError):
        locked[0]["projected_points"] = 999
    provisional = ActualResult("p1", "RB", 1, 28, "2026-09-11T01:00:00Z",
                               "provisional-feed", final=False)
    assert score_locked_recommendations(locked, [provisional])["RB"]["n"] == 0
    final = ActualResult("p1", "RB", 1, 18, "2026-09-12T01:00:00Z",
                         "final-results-source", final=True)
    report = score_locked_recommendations(locked, [final])
    assert report["RB"]["n"] == 1
    assert report["RB"]["mae"] == 3
    assert locked[0]["projected_points"] == 15


def test_position_scorecards_always_cover_all_six_positions():
    positions = ["QB", "RB", "WR", "TE", "K", "DEF"]
    projections = [projection(f"p{i}", pos, 10 + i) for i, pos in enumerate(positions)]
    kickoff = {p.player_id: KICKOFF for p in projections}
    locked = lock_recommendations(projections, week=1, kickoff_by_player=kickoff)
    actuals = [
        ActualResult(p.player_id, p.position, 1, p.projected_points + 1,
                     "2026-09-12T01:00:00Z", "final-source")
        for p in projections
    ]
    report = score_locked_recommendations(locked, actuals)
    assert set(report) == set(positions)
    assert all(report[p]["n"] == 1 for p in positions)
    assert all(report[p]["mae"] == 1 for p in positions)


def test_baseline_week_one_uses_preseason_prior_not_current_season_results():
    players = [{"player_id": "p1", "position": "RB", "name": "Player",
                "preseason_prior": 14.0}]
    rows = generate_simple_recommendations(
        players, week=1, issued_at=CUTOFF, model_version="blind-baseline-v1"
    )
    assert rows[0].projected_points == 14.0


def test_prior_week_history_excludes_target_week_and_unfinalized_rows():
    results = [
        ActualResult("p1", "WR", 1, 10, "2026-09-15T01:00:00Z", "final"),
        ActualResult("p1", "WR", 2, 30, "2026-09-22T01:00:00Z", "final"),
        ActualResult("p1", "WR", 3, 99, "2026-09-29T01:00:00Z", "provisional", False),
    ]
    assert prior_week_history(results, target_week=2, as_of="2026-09-20T23:59:00Z") == {"p1": (10,)}
    assert prior_week_history(results, target_week=2, as_of="2026-09-14T23:59:00Z") == {}


def test_learning_uses_shrinkage_and_minimum_sample_gate():
    assert rolling_bias_update([2, 4, 6]) == 0
    assert rolling_bias_update([2, 4, 6, 8], shrinkage=0.25) == 1.25
    with pytest.raises(ValueError):
        rolling_bias_update([1], shrinkage=0)


def test_naive_timestamps_are_rejected():
    with pytest.raises(ValueError, match="timezone-aware"):
        FeatureRecord("p1", "QB", "Player", 10, "2026-09-01T10:00:00",
                      2026, 0, "preseason", "source")



def test_non_finite_forecast_and_actual_values_are_rejected():
    for value in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError, match="finite"):
            projection("p1", "QB", value)
        with pytest.raises(ValueError, match="finite"):
            ActualResult("p1", "QB", 1, value, KICKOFF, "final-source")


def test_actual_result_requires_source():
    with pytest.raises(ValueError, match="source"):
        ActualResult("p1", "QB", 1, 10, KICKOFF, "")



def test_adaptive_model_starts_with_preseason_prior_and_learns_only_from_prior_weeks():
    players = [{"player_id": "p1", "position": "WR", "name": "Player",
                "preseason_prior": 10.0}]
    week_one = generate_adaptive_recommendations(
        players, week=1, issued_at=CUTOFF, model_version="dna-adaptive-v1"
    )
    assert week_one[0].projected_points == 10.0
    week_two = generate_adaptive_recommendations(
        players, week=2, issued_at="2026-09-17T12:00:00Z",
        model_version="dna-adaptive-v1", prior_points={"p1": [20.0]},
    )
    # One prior game receives 25% weight; no target-week or future result is supplied.
    assert week_two[0].projected_points == 12.5
    assert week_two[0].week == 2


def test_adaptive_model_uses_recent_form_with_preseason_shrinkage():
    players = [{"player_id": "p1", "position": "RB", "name": "Player",
                "preseason_prior": 10.0}]
    row = generate_adaptive_recommendations(
        players, week=5, issued_at="2026-10-01T12:00:00Z",
        model_version="dna-adaptive-v1",
        prior_points={"p1": [10.0, 20.0, 30.0, 40.0]},
    )[0]
    assert row.projected_points > 10.0
    assert row.projected_points < 40.0



def test_flex_pool_scores_rb_wr_te_together():
    from scripts.run_blind_backtest import score_flex_pool

    ledger = [
        {"player_id": "rb1", "position": "RB", "week": 1, "projected_points": 20.0},
        {"player_id": "wr1", "position": "WR", "week": 1, "projected_points": 10.0},
        {"player_id": "te1", "position": "TE", "week": 1, "projected_points": 5.0},
    ]
    results = [
        ActualResult("rb1", "RB", 1, 5.0, "2026-09-12T01:00:00Z", "final"),
        ActualResult("wr1", "WR", 1, 30.0, "2026-09-12T01:00:00Z", "final"),
        ActualResult("te1", "TE", 1, 10.0, "2026-09-12T01:00:00Z", "final"),
    ]
    report = score_flex_pool(ledger, results, top_k=1)
    assert report["n"] == 3
    assert report["weeks_scored"] == 1
    assert report["mae"] == pytest.approx(40.0 / 3.0)
    assert report["top_12_actual_top_12_hit_rate"] == 0.0



def test_negative_fantasy_projections_keep_valid_uncertainty_intervals():
    players = [{"player_id": "dst1", "position": "DEF", "name": "Defense",
                "preseason_prior": -4.0}]
    rows = generate_adaptive_recommendations(
        players, week=3, issued_at="2026-09-24T12:00:00Z",
        model_version="dna-adaptive-v1",
    )
    assert rows[0].projected_points == -4.0
    assert rows[0].lower_points < rows[0].projected_points < rows[0].upper_points



def test_prior_projection_errors_respect_week_and_finality_cutoff():
    ledger = [
        {"player_id": "p1", "position": "RB", "week": 1, "projected_points": 14.0},
        {"player_id": "p2", "position": "WR", "week": 1, "projected_points": 10.0},
        {"player_id": "p3", "position": "RB", "week": 2, "projected_points": 20.0},
    ]
    results = [
        ActualResult("p1", "RB", 1, 10.0, "2026-09-11T01:00:00Z", "final"),
        ActualResult("p2", "WR", 1, 12.0, "2026-09-22T01:00:00Z", "late-final"),
        ActualResult("p3", "RB", 2, 5.0, "2026-09-18T01:00:00Z", "target-week"),
    ]
    errors = prior_projection_errors(
        ledger, results, target_week=2, as_of="2026-09-20T12:00:00Z"
    )
    assert errors == {"RB": (4.0,)}


def test_position_calibration_corrects_bias_only_after_minimum_prior_sample():
    players = [{"player_id": "p1", "position": "RB", "name": "Player",
                "preseason_prior": 10.0}]
    uncalibrated = generate_calibrated_recommendations(
        players, week=4, issued_at="2026-10-01T12:00:00Z",
        model_version="dna-calibrated-v1",
        prior_points={"p1": [10.0, 10.0]},
        prior_errors_by_position={"RB": [4.0] * 20},
    )[0]
    assert uncalibrated.projected_points == 9.0
    assert uncalibrated.model_version == "dna-calibrated-v1"
    gated = generate_calibrated_recommendations(
        players, week=4, issued_at="2026-10-01T12:00:00Z",
        model_version="dna-calibrated-v1",
        prior_points={"p1": [10.0, 10.0]},
        prior_errors_by_position={"RB": [4.0] * 19},
    )[0]
    assert gated.projected_points == 10.0



def test_position_specialist_keeps_more_preseason_weight_for_defense():
    players = [{"player_id": "DST:KC", "position": "DEF", "name": "KC Defense",
                "preseason_prior": 10.0}]
    row = generate_position_specialist_recommendations(
        players, week=12, issued_at="2026-12-01T12:00:00Z",
        model_version="dna-position-specialist-v1",
        prior_points={"DST:KC": [20.0] * 10},
    )[0]
    assert row.projected_points == pytest.approx(13.0)
    assert row.model_version == "dna-position-specialist-v1"


def test_scorecard_reports_prediction_interval_coverage_and_width():
    locked = lock_recommendations(
        [projection("p1", "RB", 15)], week=1, kickoff_by_player={"p1": KICKOFF}
    )
    result = ActualResult(
        "p1", "RB", 1, 20, "2026-09-12T01:00:00Z", "final-source"
    )
    report = score_locked_recommendations(locked, [result])["RB"]
    assert report["prediction_interval_coverage"] == 0.0
    assert report["mean_prediction_interval_width"] == 6.0


def test_flex_scorecard_reports_uncertainty_coverage_and_width():
    from scripts.run_blind_backtest import score_flex_pool

    ledger = [
        {"player_id": "rb1", "position": "RB", "week": 1,
         "projected_points": 15.0, "lower_points": 10.0, "upper_points": 20.0},
        {"player_id": "wr1", "position": "WR", "week": 1,
         "projected_points": 12.0, "lower_points": 10.0, "upper_points": 14.0},
    ]
    actuals = [
        ActualResult("rb1", "RB", 1, 18.0, "2026-09-12T01:00:00Z", "final"),
        ActualResult("wr1", "WR", 1, 18.0, "2026-09-12T01:00:00Z", "final"),
    ]
    report = score_flex_pool(ledger, actuals)
    assert report["prediction_interval_coverage"] == 0.5
    assert report["mean_prediction_interval_width"] == 7.0



def test_ewma_challenger_weights_recent_games_more_than_old_games():
    players = [{"player_id": "p1", "position": "WR", "name": "Player",
                "preseason_prior": 10.0}]
    recent_up = generate_ewma_recommendations(
        players, week=5, issued_at="2026-10-01T12:00:00Z",
        model_version="dna-ewma-v1", prior_points={"p1": [5.0, 10.0, 20.0, 30.0]},
    )[0]
    reversed_history = generate_ewma_recommendations(
        players, week=5, issued_at="2026-10-01T12:00:00Z",
        model_version="dna-ewma-v1", prior_points={"p1": [30.0, 20.0, 10.0, 5.0]},
    )[0]
    assert recent_up.projected_points > reversed_history.projected_points


def test_ewma_challenger_shrinks_small_samples_to_preseason_prior():
    players = [{"player_id": "p1", "position": "RB", "name": "Player",
                "preseason_prior": 12.0}]
    row = generate_ewma_recommendations(
        players, week=2, issued_at="2026-09-17T12:00:00Z",
        model_version="dna-ewma-v1", prior_points={"p1": [40.0]},
    )[0]
    assert 12.0 < row.projected_points < 40.0
    assert row.lower_points <= row.projected_points <= row.upper_points


@pytest.mark.parametrize("kwargs", [{"decay": 0}, {"decay": 1}, {"prior_strength": 0}])
def test_ewma_challenger_rejects_invalid_hyperparameters(kwargs):
    with pytest.raises(ValueError):
        generate_ewma_recommendations(
            [{"player_id": "p1", "position": "QB", "name": "Player",
              "preseason_prior": 20.0}],
            week=2, issued_at="2026-09-17T12:00:00Z",
            model_version="dna-ewma-v1", prior_points={"p1": [20.0, 25.0]},
            **kwargs,
        )
