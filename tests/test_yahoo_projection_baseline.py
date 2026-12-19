import unittest
from datetime import datetime, timezone

from dna.yahoo_api import YahooPlayerWeekPoint, YahooPlayerWeekPointsResult
from dna.yahoo_projection_baseline import build_yahoo_rolling_baselines

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)
LEAGUE = "470.l.131831"
P1 = "470.p.101"
P2 = "470.p.102"


def result(week, rows):
    return YahooPlayerWeekPointsResult(
        league_key=LEAGUE, week=week,
        requested_player_keys=(P1, P2),
        players=tuple(
            YahooPlayerWeekPoint(
                league_key=LEAGUE, player_key=key, week=week, points=points, stats=(),
                retrieved_at=NOW, payload_sha256="a" * 64,
            )
            for key, points in rows
        ),
        missing_player_keys=tuple(key for key in (P1, P2) if key not in {r[0] for r in rows}),
        duplicate_player_keys=(), retrieved_at=NOW,
    )


class YahooProjectionBaselineTests(unittest.TestCase):
    def test_builds_three_game_rolling_baseline(self):
        results = [
            result(12, [(P1, 10), (P2, 8)]),
            result(13, [(P1, 12), (P2, 9)]),
            result(14, [(P1, 15), (P2, 7)]),
        ]
        baselines = build_yahoo_rolling_baselines(
            results, league_key=LEAGUE, player_keys=(P1, P2), target_week=16
        )
        first = baselines[0]
        self.assertEqual(first.status, "baseline_available")
        self.assertEqual(first.sample_weeks, (12, 13, 14))
        self.assertAlmostEqual(first.average_points, 12.3333333333)
        self.assertEqual(first.recent_change, 5)
        self.assertEqual(first.confidence, "low")

    def test_missing_player_week_is_not_imputed_as_zero(self):
        results = [
            result(12, [(P1, 10)]),
            result(13, [(P1, 12)]),
            result(14, [(P1, 15)]),
        ]
        baselines = build_yahoo_rolling_baselines(
            results, league_key=LEAGUE, player_keys=(P1, P2), target_week=16
        )
        self.assertEqual(baselines[0].status, "baseline_available")
        self.assertEqual(baselines[1].status, "insufficient_history")
        self.assertIsNone(baselines[1].average_points)

    def test_zero_points_is_a_valid_observed_score(self):
        results = [
            result(12, [(P1, 0)]),
            result(13, [(P1, 0)]),
            result(14, [(P1, 0)]),
        ]
        baseline = build_yahoo_rolling_baselines(
            results, league_key=LEAGUE, player_keys=(P1,), target_week=16
        )[0]
        self.assertEqual(baseline.average_points, 0)

    def test_rejects_cross_league_result(self):
        other = YahooPlayerWeekPointsResult(
            league_key="470.l.1308208", week=14, requested_player_keys=(P1,),
            players=(), missing_player_keys=(P1,), duplicate_player_keys=(),
            retrieved_at=NOW,
        )
        with self.assertRaisesRegex(ValueError, "another league"):
            build_yahoo_rolling_baselines(
                [other], league_key=LEAGUE, player_keys=(P1,), target_week=16
            )

    def test_rejects_target_week_or_future_points(self):
        with self.assertRaisesRegex(ValueError, "target/future"):
            build_yahoo_rolling_baselines(
                [result(16, [(P1, 10)])],
                league_key=LEAGUE, player_keys=(P1,), target_week=16,
            )

    def test_rejects_duplicate_player_week(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            build_yahoo_rolling_baselines(
                [result(12, [(P1, 10)]), result(12, [(P1, 12)])],
                league_key=LEAGUE, player_keys=(P1,), target_week=16,
            )


if __name__ == "__main__":
    unittest.main()
