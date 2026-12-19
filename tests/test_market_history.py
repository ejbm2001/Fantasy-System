import unittest
from datetime import datetime, timezone, timedelta

from dna.market_feed import NFLMarketLine
from dna.market_history import SQLiteMarketLineHistoryStore
from dna.models import EvidenceRecord, EvidenceStatus

T0 = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)


def line(at, spread, total, handle=None, tickets=None):
    return NFLMarketLine(
        event_id="game-1", game_date=T0 + timedelta(days=1),
        home_team="BUF", away_team="MIA", provider="Book A",
        details="BUF -3.5", spread=spread, total=total,
        home_moneyline=-170, away_moneyline=150, over_odds=-110, under_odds=-110,
        handle_pct=handle, ticket_pct=tickets, retrieved_at=at,
        evidence=EvidenceRecord(
            evidence_id=f"e-{at.isoformat()}",
            status=EvidenceStatus.INFERRED, source="market",
            retrieved_at=at, statement="market snapshot",
        ),
    )


class MarketHistoryTests(unittest.TestCase):
    def test_requires_two_observations_before_reporting_movement(self):
        store = SQLiteMarketLineHistoryStore()
        self.assertEqual(store.record([line(T0, 3.5, 47.5)]), 1)
        self.assertIsNone(store.movement("game-1", "Book A"))
        store.close()

    def test_computes_observed_spread_total_and_separate_betting_flow_changes(self):
        store = SQLiteMarketLineHistoryStore()
        self.assertEqual(store.record([line(T0, 3.5, 47.5, 54, 48)]), 1)
        self.assertEqual(store.record([
            line(T0 + timedelta(hours=2), 2.5, 49.0, 61, 53)
        ]), 1)
        movement = store.movement("game-1", "Book A")
        self.assertEqual(movement.sample_count, 2)
        self.assertEqual(movement.spread_change, -1.0)
        self.assertEqual(movement.total_change, 1.5)
        self.assertEqual(movement.first_handle_pct, 54)
        self.assertEqual(movement.latest_handle_pct, 61)
        self.assertEqual(movement.first_ticket_pct, 48)
        self.assertEqual(movement.latest_ticket_pct, 53)
        store.close()

    def test_idempotent_duplicate_snapshot_does_not_change_sample_count(self):
        store = SQLiteMarketLineHistoryStore()
        sample = line(T0, 3.5, 47.5)
        self.assertEqual(store.record([sample]), 1)
        self.assertEqual(store.record([sample]), 0)
        self.assertIsNone(store.movement("game-1", "Book A"))
        store.close()

    def test_separates_providers(self):
        store = SQLiteMarketLineHistoryStore()
        store.record([line(T0, 3.5, 47.5), line(T0 + timedelta(hours=1), 2.5, 48.5)])
        self.assertIsNone(store.movement("game-1", "Book B"))
        store.close()


if __name__ == "__main__":
    unittest.main()
