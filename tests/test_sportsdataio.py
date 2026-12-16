"""Tests for documented SportsDataIO endpoint construction and auth wiring."""
import unittest
from datetime import date

from dna.models import EventKind
from dna.providers.sportsdataio import SportsDataIOEndpoints, build_sportsdataio_adapter


class SportsDataIOTests(unittest.TestCase):
    def test_documented_endpoint_paths(self):
        endpoints = SportsDataIOEndpoints()
        self.assertEqual(
            endpoints.injuries("2026REG", 16),
            "https://api.sportsdata.io/v3/nfl/stats/json/Injuries/2026REG/16",
        )
        self.assertEqual(
            endpoints.depth_charts_all(),
            "https://api.sportsdata.io/v3/nfl/scores/json/DepthChartsAll",
        )
        self.assertEqual(
            endpoints.transactions_by_date(date(2026, 12, 15)),
            "https://api.sportsdata.io/v3/nfl/scores/json/TransactionsByDate/2026-12-15",
        )

    def test_rejects_non_https_root(self):
        with self.assertRaisesRegex(ValueError, "HTTPS"):
            SportsDataIOEndpoints("http://api.sportsdata.io/v3/nfl")

    def test_builder_uses_vendor_auth_header_without_live_call(self):
        seen = []
        payload = b'[{"id":"x","player":"RB","team":"NE","updated":"2026-12-15T18:00:00Z","note":"signed"}]'
        adapter = build_sportsdataio_adapter(
            endpoint_url="https://api.sportsdata.io/v3/nfl/scores/json/TransactionsByDate/2026-12-15",
            event_kind=EventKind.TRANSACTION,
            records_path=(),
            source_record_id_path=("id",),
            player_name_path=("player",),
            team_path=("team",),
            occurred_at_path=("updated",),
            statement_path=("note",),
            secret="test-secret",
            transport=lambda url, headers, timeout: (seen.append((url, headers)) or payload),
        )
        result = adapter.fetch_updates()
        self.assertEqual(result[0].source, "sportsdataio")
        self.assertEqual(seen[0][1]["Ocp-Apim-Subscription-Key"], "test-secret")
        self.assertNotIn("test-secret", seen[0][0])


if __name__ == "__main__":
    unittest.main()
