import unittest
from datetime import datetime, timezone

from dna.models import EvidenceStatus
from dna.stadium_registry import (
    NflStadiumRegistryAdapter,
    StadiumRegistryError,
)

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)
HEADER = "team,is_current,stadium_name,lat,lon,roof_type,city,state,country"
ROWS = (
    "BUF,True,Highmark Stadium,42.77,-78.78,Outdoors,Orchard Park,NY,United States\n"
    "ATL,True,Mercedes-Benz Stadium,33.75,-84.40,Outdoors,Atlanta,GA,United States\n"
    "BUF,False,Old Stadium,42.0,-78.0,Outdoors,Buffalo,NY,United States\n"
)


class StadiumRegistryTests(unittest.TestCase):
    def adapter(self, body=HEADER + "\n" + ROWS):
        calls = []
        instance = NflStadiumRegistryAdapter(
            transport=lambda url, timeout: calls.append(url) or body,
            clock=lambda: NOW,
            expected_team_count=2,
        )
        return instance, calls

    def test_parses_only_current_stadiums_and_classifies_retractable_roof(self):
        adapter, calls = self.adapter()
        result = adapter.fetch_current_stadiums()
        self.assertEqual(len(calls), 1)
        self.assertTrue(result.complete)
        self.assertEqual(len(result.records), 2)
        self.assertEqual(result.for_team("BUF").stadium, "Highmark Stadium")
        self.assertEqual(result.for_team("ATL").roof, "retractable")
        self.assertEqual(result.for_team("ATL").evidence.status, EvidenceStatus.INFERRED)

    def test_alias_lookup_uses_current_mapping(self):
        adapter, _ = self.adapter(
            HEADER + "\n" + "WAS,True,Northwest Stadium,38.90,-76.86,Outdoors,Landover,MD,United States\n"
        )
        result = adapter.fetch_current_stadiums()
        self.assertEqual(result.for_team("WSH").team, "WAS")

    def test_las_vegas_raiders_alias_resolves_registry_oak_key(self):
        adapter, _ = self.adapter(
            HEADER + "\n" + "OAK,True,Allegiant Stadium,36.09,-115.18,Dome,Paradise,NV,United States\n"
        )
        result = adapter.fetch_current_stadiums()
        raiders_stadium = result.for_team("LV")
        self.assertEqual(raiders_stadium.team, "OAK")
        self.assertEqual(raiders_stadium.stadium, "Allegiant Stadium")
        self.assertAlmostEqual(raiders_stadium.longitude, -115.18)

    def test_invalid_current_coordinates_are_rejected(self):
        adapter, _ = self.adapter(
            HEADER + "\n" + "BUF,True,Highmark Stadium,140,-78.78,Outdoors,Orchard Park,NY,United States\n"
        )
        result = adapter.fetch_current_stadiums()
        self.assertFalse(result.complete)
        self.assertEqual(len(result.rejected_rows), 1)

    def test_rejects_missing_required_schema(self):
        adapter, _ = self.adapter("team,stadium_name\nBUF,Highmark Stadium\n")
        with self.assertRaisesRegex(StadiumRegistryError, "missing columns"):
            adapter.fetch_current_stadiums()

    def test_rejects_naive_clock(self):
        adapter, _ = self.adapter()
        adapter.clock = lambda: datetime(2026, 12, 19, 12)
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            adapter.fetch_current_stadiums()


if __name__ == "__main__":
    unittest.main()
