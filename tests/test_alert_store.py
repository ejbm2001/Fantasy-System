"""Persistence and deduplication tests for operational alert history."""
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from dna.alert_store import SQLiteAlertStore
from dna.monitoring import OperationalAlert


NOW = datetime(2026, 12, 16, 1, tzinfo=timezone.utc)


class AlertStoreTests(unittest.TestCase):
    def test_upsert_deduplicates_and_preserves_first_seen(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "alerts.sqlite")
            alert = OperationalAlert("stable-id", "injury", "high", "event_feed",
                                     "Player status changed", NOW, "evt-1")
            store = SQLiteAlertStore(path)
            self.assertEqual(store.upsert_many([alert], seen_at=NOW), 1)
            later = datetime(2026, 12, 16, 2, tzinfo=timezone.utc)
            store.upsert_many([alert, alert], seen_at=later)
            store.close()
            reopened = SQLiteAlertStore(path)
            rows = reopened.list_alerts()
            reopened.close()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["occurrence_count"], 3)
            self.assertEqual(rows[0]["first_seen_at"], NOW.isoformat())
            self.assertEqual(rows[0]["last_seen_at"], later.isoformat())

    def test_rejects_naive_seen_time(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SQLiteAlertStore(str(Path(directory) / "alerts.sqlite"))
            with self.assertRaises(ValueError):
                store.upsert_many([], seen_at=datetime(2026, 12, 16))
            store.close()

    def test_rejects_invalid_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SQLiteAlertStore(str(Path(directory) / "alerts.sqlite"))
            with self.assertRaises(ValueError):
                store.list_alerts(limit=0)
            store.close()


if __name__ == "__main__":
    unittest.main()