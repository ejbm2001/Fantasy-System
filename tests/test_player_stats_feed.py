import unittest
from datetime import datetime, timezone

from dna.models import EvidenceStatus
from dna.player_stats_feed import (
    NflversePlayerStatsAdapter,
    PlayerStatsFeedError,
)

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)
HEADER = (
    "player_id,player_name,position,team,opponent_team,season,week,season_type,"
    "carries,targets,receptions,rushing_yards,receiving_yards,rushing_tds,"
    "receiving_tds,target_share,air_yards_share,wopr"
)
ROW = (
    "00-0031234,Example Player,WR,BUF,MIA,2026,15,REG,"
    "0,9,7,0,84,0,1,0.24,0.31,0.52"
)


class NflversePlayerStatsTests(unittest.TestCase):
    def adapter(self, body):
        calls = []
        instance = NflversePlayerStatsAdapter(
            2026,
            transport=lambda url, timeout: calls.append((url, timeout)) or body,
            clock=lambda: NOW,
        )
        return instance, calls

    def test_normalizes_weekly_targets_and_target_share(self):
        adapter, calls = self.adapter(HEADER + "\n" + ROW + "\n")
        result = adapter.fetch_records()
        self.assertIn("stats_player_week_2026.csv", calls[0][0])
        self.assertTrue(result.complete)
        record = result.records[0]
        self.assertEqual(record.player_name, "Example Player")
        self.assertEqual(record.player_id, "00-0031234")
        self.assertEqual(record.targets, 9)
        self.assertEqual(record.carries, 0)
        self.assertEqual(record.target_share, .24)
        self.assertEqual(record.air_yards_share, .31)
        self.assertEqual(record.evidence.status, EvidenceStatus.INFERRED)

    def test_missing_stats_remain_unknown_not_zero(self):
        row = ROW.replace(",9,7,", ",,7,")
        adapter, _ = self.adapter(HEADER + "\n" + row + "\n")
        record = adapter.fetch_records().records[0]
        self.assertIsNone(record.targets)

    def test_rejects_share_outside_fraction_range(self):
        row = ROW.replace(",0.24,0.31,", ",24,0.31,")
        adapter, _ = self.adapter(HEADER + "\n" + row + "\n")
        with self.assertRaisesRegex(PlayerStatsFeedError, "no usable"):
            adapter.fetch_records()


    def test_provider_na_tokens_remain_unknown(self):
        row = ROW.replace(",0.24,0.31,0.52", ",NA,N/A,nan")
        adapter, _ = self.adapter(HEADER + "\\n" + row + "\\n")
        record = adapter.fetch_records().records[0]
        self.assertIsNone(record.target_share)
        self.assertIsNone(record.air_yards_share)
        self.assertIsNone(record.wopr)

    def test_preserves_missing_player_id_as_unresolved(self):
        row = ROW.replace("00-0031234,", ",")
        adapter, _ = self.adapter(HEADER + "\n" + row + "\n")
        result = adapter.fetch_records()
        self.assertTrue(result.complete)
        self.assertEqual(result.unresolved_identity_count, 1)
        self.assertFalse(result.records[0].identity_verified)
        self.assertTrue(result.records[0].player_id.startswith("unresolved:"))

    def test_rejects_duplicate_player_week_team(self):
        adapter, _ = self.adapter(HEADER + "\n" + ROW + "\n" + ROW + "\n")
        result = adapter.fetch_records()
        self.assertEqual(len(result.records), 1)
        self.assertEqual(len(result.rejected_rows), 1)
        self.assertFalse(result.complete)

    def test_rejects_missing_required_schema(self):
        adapter, _ = self.adapter("player_id,player_name\nx,y\n")
        with self.assertRaisesRegex(PlayerStatsFeedError, "missing columns"):
            adapter.fetch_records()

    def test_rejects_naive_clock(self):
        adapter, _ = self.adapter(HEADER + "\n" + ROW + "\n")
        adapter.clock = lambda: datetime(2026, 12, 19, 12)
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            adapter.fetch_records()


if __name__ == "__main__":
    unittest.main()
