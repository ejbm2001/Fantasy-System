"""Tests for the public nflverse injury report adapter."""
import unittest
from datetime import datetime, timezone
from dna.nflverse_public import NflverseInjuryFeedConfig, NflverseInjuryReportAdapter
from dna.models import EvidenceStatus

CSV = """season,week,team,gsis_id,full_name,position,report_primary_injury,report_status,practice_status,date_modified
2026,15,KC,00-0000001,Example Player,WR,ankle,Questionable,Limited,2026-12-17T20:00:00Z
2026,15,KC,00-0000002,Second Player,RB,,Out,DNP,2026-12-17T21:00:00Z
"""

class NflversePublicTests(unittest.TestCase):
    def test_maps_rows_with_provenance_and_inferred_status(self):
        adapter = NflverseInjuryReportAdapter(
            NflverseInjuryFeedConfig(2026), transport=lambda url, timeout: CSV.encode(),
            clock=lambda: datetime(2026, 12, 18, tzinfo=timezone.utc))
        rows = adapter.fetch_updates()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].player_name, "Example Player")
        self.assertEqual(rows[0].status, EvidenceStatus.INFERRED)
        self.assertIn("Questionable", rows[0].statement)
        self.assertTrue(rows[0].source_url.startswith("https://github.com/nflverse/"))

    def test_since_filters_old_rows(self):
        adapter = NflverseInjuryReportAdapter(
            NflverseInjuryFeedConfig(2026), transport=lambda url, timeout: CSV.encode(),
            clock=lambda: datetime(2026, 12, 18, tzinfo=timezone.utc))
        rows = adapter.fetch_updates(since=datetime(2026, 12, 17, 20, 30, tzinfo=timezone.utc))
        self.assertEqual([row.player_name for row in rows], ["Second Player"])

    def test_schema_drift_fails_closed(self):
        adapter = NflverseInjuryReportAdapter(
            NflverseInjuryFeedConfig(2026), transport=lambda url, timeout: b"season,week,team",
            clock=lambda: datetime(2026, 12, 18, tzinfo=timezone.utc))
        with self.assertRaisesRegex(ValueError, "schema"):
            adapter.fetch_updates()

    def test_naive_source_timestamp_rejected(self):
        bad = CSV.replace("2026-12-17T20:00:00Z", "2026-12-17T20:00:00")
        adapter = NflverseInjuryReportAdapter(
            NflverseInjuryFeedConfig(2026), transport=lambda url, timeout: bad.encode(),
            clock=lambda: datetime(2026, 12, 18, tzinfo=timezone.utc))
        with self.assertRaisesRegex(ValueError, "timezone"):
            adapter.fetch_updates()

if __name__ == "__main__":
    unittest.main()
