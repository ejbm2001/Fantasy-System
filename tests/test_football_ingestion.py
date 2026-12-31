import unittest

from dna.football_ingestion import (
    IntervalScheduler, PlayerGameStats, ingest_player_game_stats,
)
from dna.warehouse import HistoricalWarehouse
import tempfile
from pathlib import Path


NOW = "2026-12-17T20:00:00Z"


def sample(**overrides):
    values = dict(
        provider_id="stats_vendor", source_event_id="game1-player1",
        source_url="https://provider.example/game1", player_id="p1",
        player_name="Player One", team_id="t1", team_name="Team One",
        opponent_id="t2", opponent_name="Team Two", game_id="game1",
        event_at="2026-12-16T20:00:00Z", retrieved_at="2026-12-17T12:00:00Z",
        observed_at="2026-12-17T08:00:00Z", season=2026, week=15,
        metrics=(("snap_count", 52), ("routes_run", 31), ("targets", 8),
                 ("carries", 4), ("red_zone_touches", 2)),
    )
    values.update(overrides)
    return PlayerGameStats(**values)


class FakeAdapter:
    provider_id = "stats_vendor"

    def __init__(self, rows):
        self.rows = rows
        self.calls = 0

    def fetch_player_game_stats(self, *, as_of):
        self.calls += 1
        return self.rows


class FootballIngestionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.warehouse = HistoricalWarehouse(Path(self.temp.name) / "football.sqlite3")

    def test_ingests_usage_and_box_score_metrics_with_provenance(self):
        result = ingest_player_game_stats(FakeAdapter([sample()]), self.warehouse, as_of=NOW)
        self.assertEqual(result["records_accepted"], 1)
        self.assertEqual(result["facts_written"], 5)
        rows = self.warehouse.list_facts(entity_id="p1")
        self.assertEqual({r["metric"] for r in rows},
                         {"snap_count", "routes_run", "targets", "carries", "red_zone_touches"})
        self.assertTrue(all(r["snapshot_id"] for r in rows))
        self.assertTrue(all(r["observed_at"] == "2026-12-17T08:00:00Z" for r in rows))

    def test_identical_provider_retry_is_idempotent(self):
        adapter = FakeAdapter([sample()])
        first = ingest_player_game_stats(adapter, self.warehouse, as_of=NOW)
        second = ingest_player_game_stats(adapter, self.warehouse, as_of=NOW)
        self.assertEqual(first["facts_written"], 5)
        self.assertEqual(second["facts_written"], 5)
        self.assertEqual(len(self.warehouse.list_facts(entity_id="p1")), 5)

    def test_conflicting_payload_for_same_provider_event_is_rejected(self):
        ingest_player_game_stats(FakeAdapter([sample()]), self.warehouse, as_of=NOW)
        changed = sample(metrics=(("targets", 9),))
        result = ingest_player_game_stats(FakeAdapter([changed]), self.warehouse, as_of=NOW)
        self.assertEqual(result["records_rejected"], 1)
        self.assertIn("conflict", result["errors"][0]["reason"].lower())

    def test_unknown_metric_and_negative_values_are_rejected(self):
        unknown = sample(metrics=(("made_up_stat", 4),))
        negative = sample(source_event_id="event2", metrics=(("targets", -1),))
        result = ingest_player_game_stats(FakeAdapter([unknown, negative]), self.warehouse, as_of=NOW)
        self.assertEqual(result["records_rejected"], 2)

    def test_non_finite_metrics_are_rejected(self):
        nan_row = sample(source_event_id="nan", metrics=(("targets", float("nan")),))
        inf_row = sample(source_event_id="inf", metrics=(("targets", float("inf")),))
        result = ingest_player_game_stats(FakeAdapter([nan_row, inf_row]), self.warehouse, as_of=NOW)
        self.assertEqual(result["records_rejected"], 2)
        self.assertTrue(all("finite, non-negative" in item["reason"] for item in result["errors"]))

    def test_provider_identity_must_match_adapter(self):
        row = sample(provider_id="other_provider")
        result = ingest_player_game_stats(FakeAdapter([row]), self.warehouse, as_of=NOW)
        self.assertEqual(result["records_rejected"], 1)

    def test_missing_source_observation_time_is_rejected(self):
        row = sample(observed_at=None)
        result = ingest_player_game_stats(FakeAdapter([row]), self.warehouse, as_of=NOW)
        self.assertEqual(result["records_rejected"], 1)
        self.assertIn("Source-observation timestamp is required", result["errors"][0]["reason"])

    def test_future_source_observation_time_is_rejected(self):
        row = sample(observed_at="2026-12-17T13:00:00Z")
        result = ingest_player_game_stats(FakeAdapter([row]), self.warehouse, as_of=NOW)
        self.assertEqual(result["records_rejected"], 1)

    def test_future_retrieval_time_is_rejected(self):
        row = sample(retrieved_at="2026-12-17T21:00:00Z")
        result = ingest_player_game_stats(FakeAdapter([row]), self.warehouse, as_of=NOW)
        self.assertEqual(result["records_rejected"], 1)

    def test_scheduler_runs_immediately_then_only_when_due(self):
        calls = []
        scheduler = IntervalScheduler()
        scheduler.register("player-stats", 3600, lambda now: calls.append(now) or "ok")
        self.assertEqual(len(scheduler.run_due(now=NOW)), 1)
        self.assertEqual(scheduler.run_due(now="2026-12-17T20:30:00Z"), [])
        self.assertEqual(len(scheduler.run_due(now="2026-12-17T21:00:00Z")), 1)
        self.assertEqual(len(calls), 2)

    def test_scheduler_retries_failed_jobs(self):
        calls = []
        def fail_once(now):
            calls.append(now)
            if len(calls) == 1:
                raise RuntimeError("temporary provider outage")
            return "recovered"
        scheduler = IntervalScheduler()
        scheduler.register("retry", 900, fail_once)
        self.assertEqual(scheduler.run_due(now=NOW)[0]["status"], "error")
        self.assertEqual(scheduler.run_due(now=NOW)[0]["status"], "success")

    def test_scheduler_validates_registration_and_timezone(self):
        scheduler = IntervalScheduler()
        with self.assertRaises(ValueError):
            scheduler.register("bad", 0, lambda now: None)
        with self.assertRaises(ValueError):
            scheduler.run_due(now="2026-12-17T20:00:00")


if __name__ == "__main__":
    unittest.main()
