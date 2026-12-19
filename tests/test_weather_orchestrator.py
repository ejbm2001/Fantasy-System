import unittest
from datetime import datetime, timezone
from types import SimpleNamespace

from dna.market_feed import MarketFeedResult, NFLMarketLine
from dna.models import EvidenceRecord, EvidenceStatus
from dna.stadium_registry import StadiumRegistryRecord, StadiumRegistryResult
from dna.weather_orchestrator import fetch_week_weather

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)
KICKOFF = datetime(2026, 12, 20, 18, tzinfo=timezone.utc)


def evidence(name):
    return EvidenceRecord(
        evidence_id=name, status=EvidenceStatus.INFERRED, source=name,
        retrieved_at=NOW, statement="test evidence",
    )


def line(event_id="g1", *, state="pre", city="Orchard Park", state_code="NY",
         kickoff=KICKOFF, home="BUF", away="MIA", venue_name="Highmark Stadium"):
    return NFLMarketLine(
        event_id=event_id, game_date=kickoff, home_team=home, away_team=away,
        provider="ESPN BET", details="BUF -3.5", spread=3.5, total=47.5,
        home_moneyline=-170, away_moneyline=150, over_odds=-110, under_odds=-110,
        handle_pct=None, ticket_pct=None, retrieved_at=NOW, evidence=evidence("market"),
        venue_name=venue_name, venue_city=city, venue_state=state_code,
        game_state=state,
    )


def market(lines):
    return MarketFeedResult(
        season=2026, week=16, events_seen=len(lines), lines=tuple(lines),
        events_without_odds=(), rejected=(), retrieved_at=NOW,
    )


def registry(expected=1):
    record = StadiumRegistryRecord(
        team="BUF", stadium="Highmark Stadium", latitude=42.77, longitude=-78.78,
        roof="open", source_roof_type="Outdoors", city="Orchard Park",
        state="New York", country="United States", retrieved_at=NOW,
        evidence=evidence("stadium"),
    )
    return StadiumRegistryResult((record,), NOW, expected, ())


class FakeWeatherAdapter:
    def __init__(self):
        self.calls = []

    def fetch_kickoff_weather(self, stadium, kickoff):
        self.calls.append((stadium, kickoff))
        return SimpleNamespace(
            stadium=stadium.stadium, kickoff_at=kickoff, retrieved_at=NOW,
            evidence=evidence("weather"),
        )


class WeatherOrchestratorTests(unittest.TestCase):
    def test_joins_venue_to_current_home_stadium_and_fetches_weather(self):
        adapter = FakeWeatherAdapter()
        result = fetch_week_weather(
            market([line()]), registry(), adapter, now=NOW
        )
        self.assertTrue(result.complete)
        self.assertEqual(len(result.forecasts), 1)
        self.assertEqual(result.forecasts[0].event_id, "g1")
        self.assertEqual(adapter.calls[0][0].roof, "open")

    def test_skips_completed_and_in_progress_games(self):
        adapter = FakeWeatherAdapter()
        result = fetch_week_weather(
            market([line("g1", state="post"), line("g2", state="in")]),
            registry(), adapter, now=NOW,
        )
        self.assertEqual(result.expected_games, 0)
        self.assertEqual(result.forecasts, ())
        self.assertEqual(adapter.calls, [])

    def test_alternate_or_neutral_venue_fails_closed(self):
        adapter = FakeWeatherAdapter()
        result = fetch_week_weather(
            market([line(city="London", state_code="UK")]),
            registry(), adapter, now=NOW,
        )
        self.assertFalse(result.complete)
        self.assertIn("g1:ValueError", result.rejected_events[0])
        self.assertEqual(adapter.calls, [])

    def test_unknown_past_game_state_is_held(self):
        adapter = FakeWeatherAdapter()
        result = fetch_week_weather(
            market([line(state=None, kickoff=datetime(2026, 12, 18, 18, tzinfo=timezone.utc))]),
            registry(), adapter, now=NOW,
        )
        self.assertFalse(result.complete)
        self.assertIn("game_state_or_kickoff_unknown", result.rejected_events[0])


    def test_stadium_name_can_confirm_city_alias_but_state_must_match(self):
        record = StadiumRegistryRecord(
            team="LV", stadium="Allegiant Stadium", latitude=36.09, longitude=-115.18,
            roof="closed", source_roof_type="Dome", city="Paradise",
            state="Nevada", country="United States", retrieved_at=NOW,
            evidence=evidence("stadium-lv"),
        )
        stadiums = StadiumRegistryResult((record,), NOW, 1, ())
        adapter = FakeWeatherAdapter()
        result = fetch_week_weather(
            market([line(home="LV", city="Las Vegas", state_code="NV",
                         venue_name="Allegiant Stadium")]),
            stadiums, adapter, now=NOW,
        )
        self.assertTrue(result.complete)
        self.assertEqual(len(adapter.calls), 1)
        mismatch = fetch_week_weather(
            market([line(home="LV", city="Las Vegas", state_code="CA",
                         venue_name="Allegiant Stadium")]),
            stadiums, FakeWeatherAdapter(), now=NOW,
        )
        self.assertFalse(mismatch.complete)

    def test_incomplete_stadium_registry_blocks_weather_join(self):
        with self.assertRaisesRegex(ValueError, "registry is incomplete"):
            fetch_week_weather(market([line()]), registry(expected=32), FakeWeatherAdapter(), now=NOW)

    def test_incomplete_market_feed_blocks_weather_join(self):
        partial = MarketFeedResult(
            season=2026, week=16, events_seen=1, lines=(line(),),
            events_without_odds=("g2",), rejected=(), retrieved_at=NOW,
        )
        with self.assertRaisesRegex(ValueError, "market feed must be complete"):
            fetch_week_weather(partial, registry(), FakeWeatherAdapter(), now=NOW)


if __name__ == "__main__":
    unittest.main()
