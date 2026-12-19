import unittest
from datetime import datetime, timezone

from dna.models import EvidenceRecord, EvidenceStatus
from dna.player_stats_feed import PlayerUsageRecord
from dna.player_usage import build_player_usage_trends

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)


def record(week, *, player="p1", team="BUF", position="WR", targets=8,
           carries=0, target_share=.20, wopr=.5, identity_verified=True):
    evidence = EvidenceRecord(
        evidence_id=f"e-{player}-{week}-{team}", status=EvidenceStatus.INFERRED,
        source="nflverse-weekly-player-stats", retrieved_at=NOW,
        statement="weekly usage fixture",
    )
    return PlayerUsageRecord(
        player_id=player, identity_verified=identity_verified,
        player_name=f"Player {player}", position=position, team=team,
        opponent="MIA", season=2026, week=week, season_type="REG",
        carries=carries, targets=targets, receptions=5,
        rushing_yards=0, receiving_yards=60, rushing_tds=0,
        receiving_tds=0, target_share=target_share, air_yards_share=.25,
        wopr=wopr, retrieved_at=NOW, evidence=evidence,
    )


class PlayerUsageTrendTests(unittest.TestCase):
    def test_detects_increasing_wr_target_share(self):
        trends = build_player_usage_trends([
            record(1, target_share=.10), record(2, target_share=.18),
            record(3, target_share=.25), record(4, target_share=.32),
        ])
        self.assertEqual(len(trends), 1)
        self.assertEqual(trends[0].sample_weeks, (2, 3, 4))
        self.assertAlmostEqual(trends[0].target_share_change, .14)
        self.assertEqual(trends[0].role_signal, "increasing")

    def test_detects_increasing_rb_carry_volume(self):
        trends = build_player_usage_trends([
            record(1, position="RB", targets=2, carries=5, target_share=.05),
            record(2, position="RB", targets=2, carries=8, target_share=.05),
            record(3, position="RB", targets=2, carries=12, target_share=.05),
        ])
        self.assertEqual(trends[0].role_signal, "increasing")
        self.assertEqual(trends[0].carry_volume_change, 7)

    def test_missing_usage_values_are_not_converted_to_zero(self):
        trends = build_player_usage_trends([
            record(1, targets=None, target_share=None),
            record(2, targets=None, target_share=None),
            record(3, targets=None, target_share=None),
        ])
        self.assertEqual(trends[0].role_signal, "insufficient_signal")
        self.assertIsNone(trends[0].average_targets)

    def test_unresolved_identity_is_not_joined_to_player_trend(self):
        trends = build_player_usage_trends([
            record(1, identity_verified=False),
            record(2, identity_verified=False),
            record(3, identity_verified=False),
        ])
        self.assertEqual(trends, ())

    def test_does_not_mix_player_across_teams(self):
        trends = build_player_usage_trends([
            record(1, team="BUF"), record(2, team="BUF"), record(3, team="BUF"),
            record(1, team="MIA"), record(2, team="MIA"),
        ])
        self.assertEqual(len(trends), 1)
        self.assertEqual(trends[0].team, "BUF")

    def test_duplicate_week_is_held(self):
        trends = build_player_usage_trends([
            record(1), record(2), record(2, target_share=.4)
        ])
        self.assertEqual(trends, ())


    def test_invalid_share_ratios_are_not_used_in_trend_calculation(self):
        trends = build_player_usage_trends([
            record(1, target_share=.10),
            record(2, target_share=1.2),
            record(3, target_share=.30),
        ])
        self.assertEqual(len(trends), 1)
        self.assertEqual(trends[0].target_shares, (.10, None, .30))
        self.assertAlmostEqual(trends[0].target_share_change, .20)

    def test_unknown_position_metadata_is_excluded_from_usage_trends(self):
        trends = build_player_usage_trends([
            record(1, position="UNKNOWN"),
            record(2, position="UNKNOWN"),
            record(3, position="UNKNOWN"),
        ])
        self.assertEqual(trends, ())

    def test_minimum_sample_validation(self):
        with self.assertRaisesRegex(ValueError, "at least two"):
            build_player_usage_trends([], min_appearances=1)


if __name__ == "__main__":
    unittest.main()
