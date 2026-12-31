import tempfile
import unittest
from pathlib import Path

from dna.calibration import ForecastRecord, OutcomeObservation
from dna.warehouse import HistoricalWarehouse


class WarehouseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = HistoricalWarehouse(Path(self.temp.name) / "dna.sqlite3")

    def snapshot(self, snapshot_id="s1", provider="provider_a", event="evt1"):
        return self.store.append_snapshot(
            snapshot_id=snapshot_id, provider_id=provider, source_event_id=event,
            retrieved_at="2026-12-17T12:00:00Z", payload={"targets": 7, "player": "p1"})

    def test_snapshot_hash_and_duplicate_source_event_protection(self):
        digest = self.snapshot()
        self.assertEqual(len(digest), 64)
        with self.assertRaises(Exception):
            self.snapshot(snapshot_id="s2")

    def test_facts_require_a_known_snapshot_and_keep_provenance(self):
        self.snapshot()
        self.store.append_fact(
            fact_id="f1", snapshot_id="s1", entity_type="player", entity_id="p1",
            entity_name="Player One", metric="targets", value=7, unit="count",
            event_at="2026-12-16T20:00:00Z", retrieved_at="2026-12-17T12:00:00Z",
            observed_at="2026-12-17T08:00:00Z", season=2026, week=15)
        rows = self.store.list_facts(entity_id="p1", metric="targets")
        self.assertEqual(rows[0]["value"], 7)
        self.assertEqual(rows[0]["snapshot_id"], "s1")
        self.assertEqual(rows[0]["observed_at"], "2026-12-17T08:00:00Z")

    def test_fact_rejects_non_finite_values(self):
        self.snapshot()
        for value in (float("nan"), float("inf"), float("-inf"), True):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "finite number"):
                    self.store.append_fact(
                        fact_id=f"invalid-{str(value)}", snapshot_id="s1",
                        entity_type="player", entity_id="p1", entity_name="Player One",
                        metric="targets", value=value, unit="count",
                        event_at="2026-12-16T20:00:00Z",
                        retrieved_at="2026-12-17T12:00:00Z")

    def test_fact_rejects_observation_after_retrieval(self):
        self.snapshot()
        with self.assertRaisesRegex(ValueError, "observed_at cannot be later"):
            self.store.append_fact(
                fact_id="late", snapshot_id="s1", entity_type="player", entity_id="p1",
                entity_name="Player One", metric="targets", value=7, unit="count",
                event_at="2026-12-16T20:00:00Z", retrieved_at="2026-12-17T12:00:00Z",
                observed_at="2026-12-17T13:00:00Z")

    def test_fantasy_points_require_league_and_scoring_identity(self):
        self.snapshot()
        with self.assertRaises(ValueError):
            self.store.append_fact(
                fact_id="f1", snapshot_id="s1", entity_type="player", entity_id="p1",
                entity_name="Player One", metric="fantasy_points", value=17, unit="points",
                event_at="2026-12-16T20:00:00Z", retrieved_at="2026-12-17T12:00:00Z")

    def test_league_fantasy_points_are_scoped(self):
        self.snapshot()
        for league, score in (("league_a", 18), ("league_b", 15)):
            self.store.append_fact(
                fact_id=league, snapshot_id="s1", entity_type="player", entity_id="p1",
                entity_name="Player One", metric="fantasy_points", value=score, unit="points",
                event_at="2026-12-16T20:00:00Z", retrieved_at="2026-12-17T12:00:00Z",
                league_id=league, scoring_config_id=f"scoring_{league}")
        self.assertEqual(self.store.list_facts(league_id="league_a")[0]["value"], 18)
        self.assertEqual(self.store.list_facts(league_id="league_b")[0]["value"], 15)

    def test_forecast_and_outcome_round_trip(self):
        forecast = ForecastRecord("pred1", "2026-12-17T12:00:00Z", "p1", "Player",
                                  "start_sit", "binary", "Outperforms replacement",
                                  probability=0.75)
        self.store.append_forecast(forecast)
        outcome = OutcomeObservation("out1", "pred1", "2026-12-17T20:00:00Z",
                                     "verified", "official_stats", actual_binary=True)
        self.store.append_outcome(outcome)
        forecasts, outcomes = self.store.load_calibration_records()
        self.assertEqual(forecasts, (forecast,))
        self.assertEqual(outcomes, (outcome,))

    def test_forecast_rows_are_append_only(self):
        forecast = ForecastRecord("pred1", "2026-12-17T12:00:00Z", "p1", "Player",
                                  "start_sit", "binary", "Outperforms replacement",
                                  probability=0.75)
        self.store.append_forecast(forecast)
        import sqlite3
        with sqlite3.connect(self.store.database) as db:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE prediction_forecasts SET issued_at='2026-12-18T12:00:00Z'")
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("DELETE FROM prediction_forecasts")

    def test_outcome_cannot_precede_forecast(self):
        forecast = ForecastRecord("pred1", "2026-12-17T12:00:00Z", "p1", "Player",
                                  "start_sit", "binary", "Outperforms replacement",
                                  probability=0.75)
        self.store.append_forecast(forecast)
        outcome = OutcomeObservation("out1", "pred1", "2026-12-17T11:00:00Z",
                                     "verified", "official_stats", actual_binary=True)
        with self.assertRaises(ValueError):
            self.store.append_outcome(outcome)

    def test_fact_rows_are_append_only(self):
        self.snapshot()
        self.store.append_fact(
            fact_id="f1", snapshot_id="s1", entity_type="player", entity_id="p1",
            entity_name="Player One", metric="targets", value=7, unit="count",
            event_at="2026-12-16T20:00:00Z", retrieved_at="2026-12-17T12:00:00Z")
        import sqlite3
        with sqlite3.connect(self.store.database) as db:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE historical_facts SET value=0")
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("DELETE FROM historical_facts")

    def test_integrity_check(self):
        self.assertEqual(self.store.integrity_check(), "ok")


if __name__ == "__main__":
    unittest.main()
