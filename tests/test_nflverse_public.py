"""Tests for the public nflverse injury report adapter."""
import unittest
from datetime import datetime, timezone

from dna.nflverse_public import NflverseInjuryFeedConfig, NflverseInjuryReportAdapter
from dna.models import EvidenceStatus

CSV = """season,season_type,game_type,team,week,gsis_id,position,full_name,first_name,last_name,report_primary_injury,report_secondary_injury,report_status,practice_primary_injury,practice_secondary_injury,practice_status
2026,REG,REG,KC,15,00-0000001,WR,Example Player,Example,Player,ankle,,Questionable,ankle,,Limited
2026,REG,REG,KC,15,00-0000002,RB,Second Player,Second,Player,,,Out,,,DNP
"""

class NflversePublicTests(unittest.TestCase):
    def test_maps_live_schema_rows_with_provenance_and_inferred_status(self):
        adapter = NflverseInjuryReportAdapter(
            NflverseInjuryFeedConfig(2026), transport=lambda url, timeout: CSV.encode(),
            clock=lambda: datetime(2026, 12, 18, tzinfo=timezone.utc))
        rows = adapter.fetch_updates()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].player_name, "Example Player")
        self.assertEqual(rows[0].status, EvidenceStatus.INFERRED)
        self.assertIn("Questionable", rows[0].statement)
        self.assertIn("no per-row report timestamp", rows[0].statement)
        self.assertTrue(rows[0].source_url.startswith("https://github.com/nflverse/"))


    def test_snapshot_reports_rejected_identity_rows_and_partial_completeness(self):
        bad = CSV + "2026,REG,REG,KC,15,,WR,,Example,Player,ankle,,Questionable,ankle,,Limited\n"
        adapter = NflverseInjuryReportAdapter(
            NflverseInjuryFeedConfig(2026), transport=lambda url, timeout: bad.encode(),
            clock=lambda: datetime(2026, 12, 18, tzinfo=timezone.utc))
        snapshot = adapter.fetch_snapshot()
        self.assertEqual(len(snapshot.updates), 2)
        self.assertEqual(snapshot.season_rows, 3)
        self.assertFalse(snapshot.complete)
        self.assertEqual(len(snapshot.rejected_rows), 1)

    def test_since_filter_fails_closed_without_source_timestamps(self):
        adapter = NflverseInjuryReportAdapter(
            NflverseInjuryFeedConfig(2026), transport=lambda url, timeout: CSV.encode(),
            clock=lambda: datetime(2026, 12, 18, tzinfo=timezone.utc))
        with self.assertRaisesRegex(ValueError, "no per-row source timestamp"):
            adapter.fetch_updates(since=datetime(2026, 12, 17, 20, 30, tzinfo=timezone.utc))

    def test_schema_drift_fails_closed_with_actual_headers(self):
        adapter = NflverseInjuryReportAdapter(
            NflverseInjuryFeedConfig(2026), transport=lambda url, timeout: b"season,week,team",
            clock=lambda: datetime(2026, 12, 18, tzinfo=timezone.utc))
        with self.assertRaisesRegex(ValueError, "schema"):
            adapter.fetch_updates()

    def test_naive_adapter_clock_rejected(self):
        adapter = NflverseInjuryReportAdapter(
            NflverseInjuryFeedConfig(2026), transport=lambda url, timeout: CSV.encode(),
            clock=lambda: datetime(2026, 12, 18))
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            adapter.fetch_updates()

if __name__ == "__main__":
    unittest.main()
