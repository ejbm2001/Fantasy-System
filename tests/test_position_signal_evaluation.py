import unittest

from dna.position_signal_evaluation import compare_position_ledgers


class PositionSignalEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.actuals = [
            {"player_id": "q1", "position": "QB", "week": 1, "actual_points": 20.0, "final": True},
            {"player_id": "r1", "position": "RB", "week": 1, "actual_points": 10.0, "final": True},
            {"player_id": "w1", "position": "WR", "week": 1, "actual_points": 15.0, "final": True},
            {"player_id": "t1", "position": "TE", "week": 1, "actual_points": 5.0, "final": True},
            {"player_id": "k1", "position": "K", "week": 1, "actual_points": 8.0, "final": True},
            {"player_id": "d1", "position": "DEF", "week": 1, "actual_points": 12.0, "final": True},
            {"player_id": "r2", "position": "RB", "week": 2, "actual_points": 18.0, "final": True},
            {"player_id": "w2", "position": "WR", "week": 2, "actual_points": 7.0, "final": True},
            {"player_id": "not-final", "position": "QB", "week": 2, "actual_points": 100.0, "final": False},
        ]
        self.baseline = [
            {"player_id": row["player_id"], "position": row["position"], "week": row["week"],
             "projected_points": row["actual_points"] - 2.0,
             "lower_points": row["actual_points"] - 5.0,
             "upper_points": row["actual_points"] + 5.0}
            for row in self.actuals
        ]
        self.challenger = [
            {"player_id": row["player_id"], "position": row["position"], "week": row["week"],
             "projected_points": row["actual_points"] - 1.0,
             "lower_points": row["actual_points"] - 4.0,
             "upper_points": row["actual_points"] + 4.0}
            for row in self.actuals
        ]

    def test_each_position_is_reported_separately_and_flex_is_pooled(self):
        result = compare_position_ledgers(
            self.baseline, self.challenger, self.actuals, bootstrap_samples=100
        )
        self.assertEqual(set(result), {"QB", "RB", "WR", "TE", "K", "DEF", "FLEX"})
        self.assertEqual(result["QB"]["matched_player_weeks"], 1)
        self.assertEqual(result["RB"]["matched_player_weeks"], 2)
        self.assertEqual(result["FLEX"]["matched_player_weeks"], 5)

    def test_metrics_are_paired_on_common_finalized_outcomes(self):
        result = compare_position_ledgers(
            self.baseline, self.challenger, self.actuals, bootstrap_samples=100
        )
        self.assertAlmostEqual(result["RB"]["mae_delta_challenger_minus_baseline"], -1.0)
        self.assertEqual(result["QB"]["matched_player_weeks"], 1)
        self.assertEqual(result["QB"]["weeks_scored"], 1)

    def test_intervals_and_rank_metrics_are_reported(self):
        result = compare_position_ledgers(
            self.baseline, self.challenger, self.actuals, bootstrap_samples=100
        )
        self.assertIsNotNone(result["WR"]["challenger_interval_coverage"])
        self.assertIsNotNone(result["FLEX"]["challenger_top_k_hit_rate"])
        self.assertEqual(len(result["DEF"]["mae_delta_95pct_paired_week_bootstrap"]), 2)

    def test_duplicate_player_week_rows_fail_closed(self):
        duplicate = self.baseline + [dict(self.baseline[0])]
        with self.assertRaisesRegex(ValueError, "duplicate baseline player-week"):
            compare_position_ledgers(
                duplicate, self.challenger, self.actuals, bootstrap_samples=10
            )

    def test_non_finite_points_fail_closed(self):
        broken = [dict(row) for row in self.challenger]
        broken[0]["projected_points"] = float("nan")
        with self.assertRaisesRegex(ValueError, "non-finite points value"):
            compare_position_ledgers(
                self.baseline, broken, self.actuals, bootstrap_samples=10
            )

    def test_invalid_bootstrap_settings_are_rejected(self):
        with self.assertRaises(ValueError):
            compare_position_ledgers(self.baseline, self.challenger, self.actuals, bootstrap_samples=0)


if __name__ == "__main__":
    unittest.main()
