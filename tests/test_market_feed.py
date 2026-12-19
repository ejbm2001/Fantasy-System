import json
import unittest
from datetime import datetime, timezone

from dna.market_feed import ESPNMarketAdapter, MarketFeedError
from dna.models import EvidenceStatus

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)


def event(event_id, *, with_odds=True):
    competition = {
        "competitors": [
            {"homeAway": "home", "team": {"abbreviation": "BUF"}},
            {"homeAway": "away", "team": {"abbreviation": "MIA"}},
        ]
    }
    if with_odds:
        competition["odds"] = [{
            "provider": {"name": "ESPN BET"},
            "details": "BUF -3.5",
            "spread": 3.5,
            "overUnder": 47.5,
            "overOdds": -110,
            "underOdds": -110,
            "homeTeamOdds": {"moneyLine": -175},
            "awayTeamOdds": {"moneyLine": 150},
        }]
    return {
        "id": event_id,
        "date": "2026-12-20T18:00:00Z",
        "competitions": [{**competition, "venue": {"fullName": "Highmark Stadium", "address": {"city": "Orchard Park", "state": "NY"}}}],
        "status": {"type": {"state": "pre"}},
    }


def document(events):
    return json.dumps({"events": events})


class ESPNMarketAdapterTests(unittest.TestCase):
    def adapter(self, body):
        calls = []
        instance = ESPNMarketAdapter(
            transport=lambda url, timeout: calls.append(url) or body,
            clock=lambda: NOW,
        )
        return instance, calls

    def test_parses_current_spread_total_and_moneylines(self):
        adapter, calls = self.adapter(document([event("g1")]))
        result = adapter.fetch_week(2026, 16)
        self.assertEqual(len(calls), 1)
        self.assertIn("week=16", calls[0])
        self.assertEqual(len(result.lines), 1)
        line = result.lines[0]
        self.assertEqual(line.home_team, "BUF")
        self.assertEqual(line.away_team, "MIA")
        self.assertEqual(line.spread, 3.5)
        self.assertEqual(line.total, 47.5)
        self.assertEqual(line.home_moneyline, -175)
        self.assertEqual(line.away_moneyline, 150)
        self.assertEqual(line.venue_name, "Highmark Stadium")
        self.assertEqual(line.venue_city, "Orchard Park")
        self.assertEqual(line.venue_state, "NY")
        self.assertEqual(line.game_state, "pre")
        self.assertEqual(line.handle_pct, None)
        self.assertEqual(line.ticket_pct, None)
        self.assertEqual(line.evidence.status, EvidenceStatus.INFERRED)
        self.assertTrue(result.complete)

    def test_missing_game_odds_marks_market_feed_incomplete(self):
        adapter, _ = self.adapter(document([event("g1"), event("g2", with_odds=False)]))
        result = adapter.fetch_week(2026, 16)
        self.assertEqual(result.events_without_odds, ("g2",))
        self.assertFalse(result.complete)


    def test_requires_both_spread_and_total_for_market_coverage(self):
        payload = json.loads(document([event("g1")]))
        del payload["events"][0]["competitions"][0]["odds"][0]["overUnder"]
        adapter, _ = self.adapter(json.dumps(payload))
        result = adapter.fetch_week(2026, 16)
        self.assertFalse(result.complete)
        self.assertEqual(result.lines, ())
        self.assertEqual(result.events_without_odds, ("g1",))

    def test_reads_handle_and_ticket_only_when_explicitly_supplied(self):
        payload = json.loads(document([event("g1")]))
        payload["events"][0]["competitions"][0]["odds"][0]["handlePercentage"] = 63
        payload["events"][0]["competitions"][0]["odds"][0]["ticketPct"] = 54
        adapter, _ = self.adapter(json.dumps(payload))
        line = adapter.fetch_week(2026, 16).lines[0]
        self.assertEqual(line.handle_pct, 63)
        self.assertEqual(line.ticket_pct, 54)

    def test_rejects_invalid_percentage(self):
        payload = json.loads(document([event("g1")]))
        payload["events"][0]["competitions"][0]["odds"][0]["handlePct"] = 101
        adapter, _ = self.adapter(json.dumps(payload))
        result = adapter.fetch_week(2026, 16)
        self.assertFalse(result.complete)
        self.assertIn("handle percentage", result.rejected[0])

    def test_rejects_missing_event_array(self):
        adapter, _ = self.adapter(json.dumps({"items": []}))
        with self.assertRaisesRegex(MarketFeedError, "events array"):
            adapter.fetch_week(2026, 16)

    def test_rejects_naive_clock(self):
        adapter, _ = self.adapter(document([event("g1")]))
        adapter.clock = lambda: datetime(2026, 12, 19, 12)
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            adapter.fetch_week(2026, 16)


if __name__ == "__main__":
    unittest.main()
