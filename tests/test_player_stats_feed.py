import unittest
from datetime import datetime, timezone
from io import BytesIO

import pyarrow as pa
import pyarrow.parquet as pq

from dna.models import EvidenceStatus
from dna.player_stats_feed import (
    NflversePlayerStatsAdapter,
    PlayerStatsFeedError,
)

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)
ROW = {
    "player_id": "00-0031234",
    "player_name": "Example Player",
    "position": "WR",
    "team": "BUF",
    "opponent_team": "MIA",
    "season": 2026,
    "week": 15,
    "season_type": "REG",
    "carries": 0,
    "targets": 9,
    "receptions": 7,
    "rushing_yards": 0.0,
    "receiving_yards": 84.0,
    "rushing_tds": 0,
    "receiving_tds": 1,
    "target_share": 0.24,
    "air_yards_share": 0.31,
    "wopr": 0.52,
    "completions": 0,
    "attempts": 0,
    "passing_yards": 0.0,
    "passing_tds": 0,
    "passing_interceptions": 0,
    "sacks_suffered": 0,
    "sack_fumbles_lost": 0,
    "rushing_fumbles_lost": 0,
    "receiving_fumbles_lost": 0,
    "passing_2pt_conversions": 0,
    "rushing_2pt_conversions": 0,
    "receiving_2pt_conversions": 0,
    "special_teams_tds": 0,
    "fantasy_points": 15.4,
    "fantasy_points_ppr": 22.4,
}


def parquet_bytes(rows):
    sink = BytesIO()
    pq.write_table(pa.Table.from_pylist(rows), sink)
    return sink.getvalue()


class NflversePlayerStatsTests(unittest.TestCase):
    def adapter(self, body):
        calls = []
        instance = NflversePlayerStatsAdapter(
            2026,
            transport=lambda url, timeout: calls.append((url, timeout)) or body,
            clock=lambda: NOW,
        )
        return instance, calls

    def test_normalizes_weekly_usage_and_full_scoring_stats(self):
        adapter, calls = self.adapter(parquet_bytes([ROW]))
        result = adapter.fetch_records()
        self.assertIn("stats_player_week_2026.parquet", calls[0][0])
        self.assertTrue(result.complete)
        record = result.records[0]
        self.assertEqual(record.player_name, "Example Player")
        self.assertEqual(record.player_id, "00-0031234")
        self.assertEqual(record.targets, 9)
        self.assertEqual(record.carries, 0)
        self.assertEqual(record.target_share, .24)
        self.assertEqual(record.air_yards_share, .31)
        self.assertEqual(record.passing_yards, 0)
        self.assertEqual(record.interceptions, 0)
        self.assertEqual(record.fantasy_points_ppr, 22.4)
        self.assertEqual(record.evidence.status, EvidenceStatus.INFERRED)

    def test_missing_stats_remain_unknown_not_zero(self):
        row = dict(ROW, targets=None, target_share=None)
        adapter, _ = self.adapter(parquet_bytes([row]))
        record = adapter.fetch_records().records[0]
        self.assertIsNone(record.targets)
        self.assertIsNone(record.target_share)

    def test_preserves_out_of_range_shares_with_quality_flags(self):
        row = dict(ROW, target_share=1.2, air_yards_share=-0.2)
        adapter, _ = self.adapter(parquet_bytes([row]))
        result = adapter.fetch_records()
        self.assertTrue(result.complete)
        self.assertEqual(result.records[0].target_share, 1.2)
        self.assertEqual(result.records[0].air_yards_share, -0.2)
        self.assertIn("target_share_outside_fraction_range", result.records[0].data_quality_flags)
        self.assertIn("air_yards_share_outside_fraction_range", result.records[0].data_quality_flags)

    def test_preserves_negative_yardage_as_valid_stat(self):
        row = dict(ROW, rushing_yards=-3, receiving_yards=-2)
        adapter, _ = self.adapter(parquet_bytes([row]))
        record = adapter.fetch_records().records[0]
        self.assertEqual(record.rushing_yards, -3)
        self.assertEqual(record.receiving_yards, -2)

    def test_preserves_missing_player_id_as_unresolved(self):
        row = dict(ROW, player_id="")
        adapter, _ = self.adapter(parquet_bytes([row]))
        result = adapter.fetch_records()
        self.assertTrue(result.complete)
        self.assertEqual(result.unresolved_identity_count, 1)
        self.assertFalse(result.records[0].identity_verified)
        self.assertTrue(result.records[0].player_id.startswith("unresolved:"))

    def test_rejects_duplicate_player_week_team(self):
        adapter, _ = self.adapter(parquet_bytes([ROW, ROW]))
        result = adapter.fetch_records()
        self.assertEqual(len(result.records), 1)
        self.assertEqual(len(result.rejected_rows), 1)
        self.assertFalse(result.complete)

    def test_rejects_missing_required_schema(self):
        adapter, _ = self.adapter(parquet_bytes([{"player_id": "p1", "player_name": "x"}]))
        with self.assertRaisesRegex(PlayerStatsFeedError, "missing columns"):
            adapter.fetch_records()

    def test_rejects_naive_clock(self):
        adapter, _ = self.adapter(parquet_bytes([ROW]))
        adapter.clock = lambda: datetime(2026, 12, 19, 12)
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            adapter.fetch_records()


if __name__ == "__main__":
    unittest.main()
