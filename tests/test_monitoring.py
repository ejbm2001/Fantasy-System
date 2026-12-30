"""Tests for refresh orchestration and deterministic alert generation."""
import unittest
from datetime import datetime, timedelta, timezone

from dna.data_ingestion import RawNFLUpdate
from dna.models import EventKind, EvidenceStatus
from dna.monitoring import refresh_adapters, build_alerts
from dna.contract_monitoring import ContractSnapshot, detect_contract_change
from dna.reliability import SourceHealthRegistry


NOW = datetime(2026, 12, 15, 20, tzinfo=timezone.utc)


def update(source="feed-a", record="1", kind=EventKind.INJURY, statement="Starter ruled out"):
    return RawNFLUpdate(
        source, record, kind, "Example Player", "Example Team",
        NOW - timedelta(minutes=5), NOW - timedelta(minutes=1),
        EvidenceStatus.VERIFIED, statement, "https://example.com/report",
    )


class Adapter:
    def __init__(self, source, updates=(), error=None):
        self.source_name, self.updates, self.error = source, updates, error

    def fetch_updates(self, *, since=None):
        if self.error:
            raise self.error
        return self.updates


class MonitoringTests(unittest.TestCase):
    def test_contract_changes_create_deduplicable_review_alerts(self):
        from dna.models import EvidenceRecord
        evidence = EvidenceRecord(
            "contract-evidence", EvidenceStatus.VERIFIED, "official-team",
            NOW - timedelta(hours=1), "Extension announced", "https://example.com/extension",
        )
        snapshot = ContractSnapshot(
            "player-1", "Example Player", "Example Team", "WR", NOW - timedelta(hours=1),
            "Extension", 3, 30000000, 10000000, 20000000, 2029, evidence,
        )
        change = detect_contract_change(snapshot)
        refresh = refresh_adapters([], now=NOW)
        alerts = build_alerts(refresh, contract_changes=(change,))
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].category, "contract_change")
        self.assertIn("unproven", alerts[0].summary)

    def test_refresh_keeps_partial_success_and_reports_failed_source(self):
        registry = SourceHealthRegistry()
        result = refresh_adapters(
            [Adapter("feed-a", [update()]), Adapter("feed-b", error=TimeoutError("secret"))],
            now=NOW, registry=registry,
        )
        self.assertEqual(result.successful_sources, ("feed-a",))
        self.assertEqual(result.failed_sources[0].source, "feed-b")
        self.assertEqual(result.failed_sources[0].error_type, "TimeoutError")
        self.assertEqual(len(result.ingestion.signals), 1)
        self.assertTrue(result.partial)
        self.assertEqual(registry.snapshot("feed-a", now=NOW).state.value, "healthy")
        self.assertEqual(registry.snapshot("feed-b", now=NOW).state.value, "degraded")

    def test_failed_only_poll_is_not_reported_as_empty_success(self):
        result = refresh_adapters(
            [Adapter("feed-a", error=ConnectionError("failed"))], now=NOW,
        )
        self.assertTrue(result.wholly_failed)
        self.assertEqual(result.successful_sources, ())
        self.assertEqual(len(result.failed_sources), 1)
        self.assertEqual(len(result.ingestion.signals), 0)

    def test_successful_empty_feed_is_distinct_from_failed_feed(self):
        result = refresh_adapters([Adapter("feed-a", [])], now=NOW)
        self.assertFalse(result.wholly_failed)
        self.assertEqual(result.successful_sources, ("feed-a",))
        self.assertEqual(result.failed_sources, ())

    def test_since_cursor_is_passed_to_each_adapter(self):
        cursor = NOW - timedelta(hours=1)
        class CursorAdapter(Adapter):
            seen = None
            def fetch_updates(self, *, since=None):
                self.seen = since
                return ()
        adapter = CursorAdapter("feed-a")
        refresh_adapters([adapter], now=NOW, since=cursor)
        self.assertEqual(adapter.seen, cursor)

    def test_alerts_for_events_failures_and_conflicts_are_stable(self):
        rows = [
            Adapter("feed-a", [update()]),
            Adapter("feed-b", [update("feed-b", "2", statement="Starter questionable")]),
            Adapter("feed-c", error=TimeoutError()),
        ]
        result = refresh_adapters(rows, now=NOW)
        first = build_alerts(result)
        second = build_alerts(result)
        self.assertEqual([a.alert_id for a in first], [a.alert_id for a in second])
        self.assertIn("player_status_change", {a.category for a in first})
        self.assertIn("source_poll_failed", {a.category for a in first})
        self.assertIn("evidence_conflict", {a.category for a in first})

    def test_alerts_include_nonhealthy_source_snapshots(self):
        registry = SourceHealthRegistry()
        registry.record_failure("feed-a", at=NOW, error=TimeoutError())
        result = refresh_adapters([], now=NOW)
        alerts = build_alerts(result, health=[registry.snapshot("feed-a", now=NOW)])
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].category, "source_health")


if __name__ == "__main__":
    unittest.main()
