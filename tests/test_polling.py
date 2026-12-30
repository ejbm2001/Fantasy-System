"""Durable per-source polling runner tests."""
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dna.alert_store import SQLiteAlertStore
from dna.models import EventKind, EvidenceStatus
from dna.data_ingestion import RawNFLUpdate
from dna.polling import NFLPollingRunner, SQLitePollingStateStore
from dna.reliability import SQLiteSourceHealthRegistry, SourceHealthState

NOW = datetime(2026, 12, 16, 2, tzinfo=timezone.utc)


class Adapter:
    def __init__(self, source, rows=(), error=None):
        self.source_name, self.rows, self.error, self.seen_since = source, rows, error, None

    def fetch_updates(self, *, since=None):
        self.seen_since = since
        if self.error:
            raise self.error
        return self.rows


def row(source):
    return RawNFLUpdate(
        source, "provider-record-1", EventKind.INJURY, "Test Player", "Test Team",
        NOW - timedelta(minutes=2), NOW - timedelta(minutes=1),
        EvidenceStatus.VERIFIED, "Listed as out", "https://example.com/report",
    )


class PollingRunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        db = str(Path(self.temp.name) / "polling.sqlite")
        self.state = SQLitePollingStateStore(db)
        self.health = SQLiteSourceHealthRegistry(db)
        self.alerts = SQLiteAlertStore(db)
        self.runner = NFLPollingRunner(
            state_store=self.state, health_registry=self.health,
            alert_store=self.alerts, clock=lambda: NOW,
            overlap=timedelta(minutes=10),
        )

    def tearDown(self):
        self.state.close()
        self.health.close()
        self.alerts.close()
        self.temp.cleanup()

    def test_successful_sources_advance_independent_cursors(self):
        first = Adapter("injuries", [row("injuries")])
        second = Adapter("transactions", [row("transactions")])
        cycle = self.runner.run([first, second])
        self.assertEqual(cycle.refresh.successful_sources, ("injuries", "transactions"))
        self.assertEqual(len(cycle.refresh.ingestion.signals), 1)
        self.assertEqual(set(self.state.snapshot()), {"injuries", "transactions"})
        self.assertIsNone(first.seen_since)
        self.assertIsNone(second.seen_since)

    def test_failure_does_not_advance_cursor_and_partial_success_is_preserved(self):
        good = Adapter("injuries", [row("injuries")])
        bad = Adapter("transactions", error=TimeoutError("do not persist this secret"))
        cycle = self.runner.run([good, bad])
        self.assertTrue(cycle.refresh.partial)
        self.assertEqual(cycle.refresh.successful_sources, ("injuries",))
        self.assertEqual(cycle.refresh.failed_sources[0].error_type, "TimeoutError")
        self.assertEqual(set(self.state.snapshot()), {"injuries"})
        self.assertEqual(self.health.snapshot("transactions", now=NOW).state, SourceHealthState.DEGRADED)
        self.assertNotIn("do not persist", repr(self.alerts.list_alerts()))

    def test_persisted_cursor_is_reused_with_overlap(self):
        self.runner.run([Adapter("injuries")])
        later = NOW + timedelta(minutes=30)
        runner = NFLPollingRunner(
            state_store=self.state, health_registry=self.health,
            alert_store=self.alerts, clock=lambda: later,
            overlap=timedelta(minutes=10),
        )
        adapter = Adapter("injuries")
        runner.run([adapter])
        self.assertEqual(adapter.seen_since, NOW - timedelta(minutes=10))

    def test_successful_empty_feed_advances_cursor_but_failure_does_not(self):
        self.runner.run([Adapter("empty")])
        self.assertIn("empty", self.state.snapshot())
        self.runner.run([Adapter("broken", error=ConnectionError())])
        self.assertNotIn("broken", self.state.snapshot())

    def test_alerts_are_persisted_and_repeatable(self):
        adapter = Adapter("injuries", [row("injuries")])
        self.runner.run([adapter])
        rows = self.alerts.list_alerts()
        self.assertTrue(any(item["category"] == "player_status_change" for item in rows))
        self.runner.run([adapter])
        repeated = self.alerts.list_alerts()
        event_alert = next(item for item in repeated if item["category"] == "player_status_change")
        self.assertEqual(event_alert["occurrence_count"], 2)

    def test_runner_rejects_naive_clock(self):
        runner = NFLPollingRunner(
            state_store=self.state, health_registry=self.health,
            alert_store=self.alerts, clock=lambda: datetime(2026, 12, 16),
        )
        with self.assertRaises(ValueError):
            runner.run([])


if __name__ == "__main__":
    unittest.main()
