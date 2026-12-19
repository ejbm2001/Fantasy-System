import unittest
from datetime import datetime, timezone

from dna.models import EvidenceStatus
from dna.snap_counts_feed import (
    NflverseSnapCountsAdapter,
    SnapCountsFeedError,
)

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)
HEADER = (
    "game_id,season,game_type,week,player,pfr_player_id,position,team,opponent,"
    "offense_snaps,offense_pct,defense_snaps,defense_pct,st_snaps,st_pct"
)
ROW = (
    "2026_15_BUF_MIA,2026,REG,15,Example Player,ExamPl00,WR,BUF,MIA,"
    "52,0.82,0,0,4,0.10"
)


class NflverseSnapCountsTests(unittest.TestCase):
    def adapter(self, body):
        calls = []
        instance = NflverseSnapCountsAdapter(
            2026,
            transport=lambda url, timeout: calls.append((url, timeout)) or body,
            clock=lambda: NOW,
        )
        return instance, calls

    def test_normalizes_weekly_snap_counts_with_inferred_evidence(self):
        adapter, calls = self.adapter(HEADER + "\n" + ROW + "\n")
        result = adapter.fetch_records()
        self.assertIn("snap_counts_2026.csv", calls[0][0])
        self.assertEqual(result.season, 2026)
        self.assertEqual(len(result.records), 1)
        record = result.records[0]
        self.assertEqual(record.player_name, "Example Player")
        self.assertEqual(record.pfr_player_id, "ExamPl00")
        self.assertEqual(record.offense_pct, 0.82)
        self.assertEqual(record.week, 15)
        self.assertEqual(record.evidence.status, EvidenceStatus.INFERRED)
        self.assertEqual(record.retrieved_at, NOW)

    def test_rejects_missing_required_columns(self):
        adapter, _ = self.adapter("game_id,season\nfoo,2026\n")
        with self.assertRaisesRegex(SnapCountsFeedError, "missing columns"):
            adapter.fetch_records()

    def test_rejects_mismatched_season_without_losing_other_rows(self):
        bad = ROW.replace(",2026,", ",2025,")
        adapter, _ = self.adapter(HEADER + "\n" + bad + "\n" + ROW + "\n")
        result = adapter.fetch_records()
        self.assertEqual(len(result.records), 1)
        self.assertEqual(len(result.rejected_rows), 1)
        self.assertIn("season does not match", result.rejected_rows[0])

    def test_rejects_invalid_percentage(self):
        bad = ROW.replace(",0.82,", ",120,")
        adapter, _ = self.adapter(HEADER + "\n" + bad + "\n")
        with self.assertRaisesRegex(SnapCountsFeedError, "no usable"):
            adapter.fetch_records()


    def test_preserves_missing_pfr_identity_as_unresolved_without_guessing(self):
        row = ROW.replace("ExamPl00", "")
        adapter, _ = self.adapter(HEADER + "\n" + row + "\n")
        result = adapter.fetch_records()
        self.assertTrue(result.complete)
        self.assertEqual(result.unresolved_identity_count, 1)
        self.assertFalse(result.records[0].identity_verified)
        self.assertTrue(result.records[0].pfr_player_id.startswith("unresolved:"))


    def test_preserves_missing_position_as_unknown_without_guessing(self):
        row = ROW.replace(",WR,BUF,", ",,BUF,")
        adapter, _ = self.adapter(HEADER + "\\n" + row + "\\n")
        result = adapter.fetch_records()
        self.assertTrue(result.complete)
        self.assertEqual(result.records[0].position, "UNKNOWN")
        self.assertTrue(result.records[0].identity_verified)

    def test_rejects_duplicate_game_player_identity(self):
        adapter, _ = self.adapter(HEADER + "\n" + ROW + "\n" + ROW + "\n")
        result = adapter.fetch_records()
        self.assertEqual(len(result.records), 1)
        self.assertIn("duplicate", result.rejected_rows[0])

    def test_rejects_naive_clock(self):
        adapter, _ = self.adapter(HEADER + "\n" + ROW + "\n")
        adapter.clock = lambda: datetime(2026, 12, 19, 12)
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            adapter.fetch_records()


if __name__ == "__main__":
    unittest.main()
