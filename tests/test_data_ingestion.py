"""Regression tests for provider-neutral NFL event ingestion."""

import unittest
from datetime import datetime, timedelta, timezone

from dna.data_ingestion import (
    RawNFLUpdate, ingest_from_adapters, normalize_updates,
)
from dna.models import EventKind, EvidenceStatus


class FakeAdapter:
    source_name = "test-feed"

    def __init__(self, updates):
        self.updates = updates

    def fetch_updates(self, *, since=None):
        return self.updates


class IngestionTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 15, 20, 0, tzinfo=timezone.utc)

    def update(self, **overrides):
        values = dict(
            source="test-feed",
            source_record_id="record-1",
            kind=EventKind.INJURY,
            player_name="Example RB",
            team="Example Team",
            occurred_at=self.now - timedelta(hours=1),
            retrieved_at=self.now - timedelta(minutes=2),
            status=EvidenceStatus.VERIFIED,
            statement="Player is listed out.",
            source_url="https://example.com/injury",
        )
        values.update(overrides)
        return RawNFLUpdate(**values)

    def test_normalizes_signal_and_preserves_source_provenance(self):
        result = normalize_updates([self.update()], now=self.now)
        self.assertEqual(len(result.signals), 1)
        self.assertEqual(result.signals[0].kind, EventKind.INJURY)
        self.assertEqual(result.evidence[0].source, "test-feed")
        self.assertEqual(result.evidence[0].source_url, "https://example.com/injury")
        self.assertEqual(result.evidence[0].status, EvidenceStatus.VERIFIED)

    def test_stale_evidence_is_downgraded_to_unknown(self):
        stale = self.update(retrieved_at=self.now - timedelta(days=5))
        result = normalize_updates([stale], now=self.now)
        self.assertEqual(result.evidence[0].status, EvidenceStatus.UNKNOWN)

    def test_duplicate_provider_record_is_ignored(self):
        update = self.update()
        result = normalize_updates([update, update], now=self.now)
        self.assertEqual(result.duplicates_ignored, 1)
        self.assertEqual(len(result.evidence), 1)

    def test_conflicting_sources_are_flagged_not_silently_resolved(self):
        first = self.update()
        second = self.update(
            source="second-feed",
            source_record_id="record-2",
            statement="Player is questionable.",
        )
        result = normalize_updates([first, second], now=self.now)
        self.assertEqual(len(result.conflicts), 1)
        self.assertEqual(len(result.signals), 1)
        self.assertEqual(len(result.evidence), 2)

    def test_implausible_future_event_is_rejected(self):
        future = self.update(occurred_at=self.now + timedelta(hours=1))
        result = normalize_updates([future], now=self.now)
        self.assertEqual(len(result.signals), 0)
        self.assertEqual(len(result.rejected), 1)

    def test_naive_timestamp_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            self.update(retrieved_at=datetime(2026, 12, 15))

    def test_adapter_source_mismatch_fails_closed(self):
        update = self.update(source="unexpected-feed")
        with self.assertRaisesRegex(ValueError, "mismatched source"):
            ingest_from_adapters([FakeAdapter([update])], now=self.now)

    def test_adapter_fetches_and_normalizes(self):
        result = ingest_from_adapters(
            [FakeAdapter([self.update()])], now=self.now
        )
        self.assertEqual(len(result.signals), 1)


if __name__ == "__main__":
    unittest.main()
