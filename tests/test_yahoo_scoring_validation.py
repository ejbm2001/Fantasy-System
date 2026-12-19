import unittest
from datetime import datetime, timezone

from dna.yahoo_api import YahooPlayerWeekPoint
from dna.yahoo_scoring_validation import validate_yahoo_player_points
from dna.yahoo_truth import YahooLeagueTruth, YahooStatCategory

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)


def league():
    return YahooLeagueTruth(
        league_key="470.l.131831", week=16,
        team_keys=("470.l.131831.t.1", "470.l.131831.t.2"),
        settings_verified=True, scoring_type="head", num_teams=2,
        roster_positions=(("QB", 1),),
        scoring_modifiers=(("4", ".04"), ("5", "6")),
        stat_categories=(
            YahooStatCategory("4", "Passing Yards", "Pass Yds", 1, ("O",)),
            YahooStatCategory("5", "Passing Touchdowns", "Pass TD", 2, ("O",)),
        ),
        standings=(), rosters=(), retrieved_at=NOW, payload_hashes=(),
    )


def player(points, stats):
    return YahooPlayerWeekPoint(
        league_key="470.l.131831", player_key="470.p.101", week=15, points=points,
        stats=tuple(stats), retrieved_at=NOW, payload_sha256="a" * 64,
    )


class YahooScoringValidationTests(unittest.TestCase):
    def test_recomputes_exact_league_points(self):
        result = validate_yahoo_player_points(
            player(16.0, [("4", "250"), ("5", "1")]), league()
        )
        self.assertEqual(result.status, "consistent")
        self.assertEqual(result.recomputed_points, 16.0)
        self.assertEqual(result.delta, 0)

    def test_detects_mismatch(self):
        result = validate_yahoo_player_points(
            player(18.0, [("4", "250"), ("5", "1")]), league()
        )
        self.assertEqual(result.status, "mismatch")
        self.assertAlmostEqual(result.delta, -2.0)

    def test_missing_scoring_stat_is_incomplete_not_zero(self):
        result = validate_yahoo_player_points(
            player(10.0, [("4", "250")]), league()
        )
        self.assertEqual(result.status, "incomplete_stat_payload")
        self.assertEqual(result.missing_stat_ids, ("5",))
        self.assertIsNone(result.recomputed_points)

    def test_duplicate_stat_ids_are_held(self):
        result = validate_yahoo_player_points(
            player(16.0, [("4", "250"), ("4", "251"), ("5", "1")]), league()
        )
        self.assertEqual(result.status, "incomplete_stat_payload")
        self.assertEqual(result.duplicate_stat_ids, ("4",))

    def test_missing_reported_points_are_unknown(self):
        result = validate_yahoo_player_points(
            player(None, [("4", "250"), ("5", "1")]), league()
        )
        self.assertEqual(result.status, "missing_reported_points")


    def test_rejects_player_points_from_another_league(self):
        other = YahooPlayerWeekPoint(
            league_key="470.l.1308208", player_key="470.p.101", week=15,
            points=16.0, stats=(("4", "250"), ("5", "1")),
            retrieved_at=NOW, payload_sha256="a" * 64,
        )
        with self.assertRaisesRegex(ValueError, "another league"):
            validate_yahoo_player_points(other, league())

    def test_rejects_negative_tolerance(self):
        with self.assertRaisesRegex(ValueError, "non-negative"):
            validate_yahoo_player_points(
                player(16.0, [("4", "250"), ("5", "1")]), league(), tolerance=-1
            )


if __name__ == "__main__":
    unittest.main()
