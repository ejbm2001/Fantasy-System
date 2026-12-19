import json
import unittest
from datetime import datetime, timezone

from dna.models import EvidenceStatus
from dna.team_standings_feed import ESPNStandingsAdapter, StandingsFeedError

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)


def entry(team, wins, losses, *, seed=1, clinched="true"):
    stats = [
        {"name": "wins", "value": wins},
        {"name": "losses", "value": losses},
        {"name": "ties", "value": 0},
        {"name": "winPercent", "value": wins / (wins + losses)},
        {"name": "pointsFor", "value": 400},
        {"name": "pointsAgainst", "value": 300},
        {"name": "playoffSeed", "value": seed},
        {"name": "gamesBehind", "value": 0},
        {"name": "clinched", "value": clinched},
        {"name": "eliminated", "value": "false"},
    ]
    return {
        "team": {
            "id": "1" if team == "BUF" else "2",
            "abbreviation": team,
            "displayName": team + " Team",
        },
        "stats": stats,
        "summary": f"{wins}-{losses}",
    }


def payload(entries=None):
    return json.dumps({
        "children": [
            {"name": "AFC East", "standings": {"entries": entries or [
                entry("BUF", 11, 3), entry("MIA", 8, 6, seed=2, clinched="unknown")
            ]}}
        ]
    })


class ESPNStandingsAdapterTests(unittest.TestCase):
    def adapter(self, body=None):
        calls = []
        instance = ESPNStandingsAdapter(
            transport=lambda url, timeout: calls.append(url) or (body or payload()),
            clock=lambda: NOW,
            expected_team_count=2,
        )
        return instance, calls

    def test_parses_team_records_seeds_and_explicit_clinch_markers(self):
        adapter, calls = self.adapter()
        result = adapter.fetch_standings(2026)
        self.assertIn("season=2026", calls[0])
        self.assertTrue(result.complete)
        self.assertEqual(len(result.teams), 2)
        buf = next(item for item in result.teams if item.team == "BUF")
        self.assertEqual(buf.wins, 11)
        self.assertEqual(buf.losses, 3)
        self.assertEqual(buf.conference, "AFC")
        self.assertEqual(buf.division, "East")
        self.assertEqual(buf.playoff_seed, 1)
        self.assertTrue(buf.clinched)
        self.assertFalse(buf.eliminated)
        self.assertEqual(buf.evidence.status, EvidenceStatus.INFERRED)

    def test_unknown_clinch_marker_remains_unknown(self):
        adapter, _ = self.adapter()
        result = adapter.fetch_standings(2026)
        mia = next(item for item in result.teams if item.team == "MIA")
        self.assertIsNone(mia.clinched)

    def test_missing_record_fields_are_rejected(self):
        bad = {
            "team": {"id": "3", "abbreviation": "KC", "displayName": "Kansas City"},
            "stats": [{"name": "pointsFor", "value": 300}],
        }
        adapter, _ = self.adapter(payload([bad, entry("BUF", 11, 3)]))
        result = adapter.fetch_standings(2026)
        self.assertFalse(result.complete)
        self.assertEqual(len(result.rejected_rows), 1)

    def test_duplicate_team_row_fails_completeness(self):
        adapter, _ = self.adapter(payload([entry("BUF", 11, 3), entry("BUF", 10, 4)]))
        result = adapter.fetch_standings(2026)
        self.assertFalse(result.complete)
        self.assertIn("duplicate team row", result.rejected_rows[0])

    def test_rejects_missing_entries(self):
        adapter, _ = self.adapter(json.dumps({"children": []}))
        with self.assertRaisesRegex(StandingsFeedError, "entries are missing"):
            adapter.fetch_standings(2026)

    def test_rejects_naive_clock(self):
        adapter, _ = self.adapter()
        adapter.clock = lambda: datetime(2026, 12, 19, 12)
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            adapter.fetch_standings(2026)


if __name__ == "__main__":
    unittest.main()
