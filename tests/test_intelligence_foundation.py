"""Tests for D.N.A.'s first evidence-to-opportunity vertical slice."""

import unittest
from datetime import datetime, timezone

from dna.models import (
    EventKind, EvidenceRecord, EvidenceStatus, ImpactLink, NFLSignal,
)
from dna.opportunities import detect_opportunities


class OpportunityDetectionTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 15, 20, 0, tzinfo=timezone.utc)
        self.evidence = {
            "injury-report": EvidenceRecord(
                "injury-report", EvidenceStatus.VERIFIED, "official injury report",
                self.now, "Starting running back is listed out."
            ),
            "depth-chart": EvidenceRecord(
                "depth-chart", EvidenceStatus.INFERRED, "team depth chart analysis",
                self.now, "Backup is next in line for additional work."
            ),
        }
        self.signal = NFLSignal(
            "event-1", EventKind.INJURY, "Starting RB", "Example Team", self.now,
            ("injury-report",),
        )
        self.link = ImpactLink(
            "event-1", "Backup RB", "Example Team", "direct_replacement",
            "The backup may inherit additional carries while the starter is out.",
            ("depth-chart",),
        )

    def test_injury_creates_inferred_candidate_with_provenance(self):
        result = detect_opportunities([self.signal], [self.link], self.evidence)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].player_name, "Backup RB")
        self.assertEqual(result[0].conclusion_status, EvidenceStatus.INFERRED)
        self.assertEqual({item.evidence_id for item in result[0].evidence},
                         {"injury-report", "depth-chart"})
        self.assertEqual(result[0].evidence_strength, "moderate")

    def test_missing_evidence_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "missing evidence records"):
            detect_opportunities([self.signal], [self.link], {})

    def test_unmatched_event_does_not_create_candidate(self):
        result = detect_opportunities([self.signal], [], self.evidence)
        self.assertEqual(result, [])

    def test_naive_timestamps_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            EvidenceRecord("bad", EvidenceStatus.UNKNOWN, "source",
                           datetime(2026, 12, 15), "No timestamp zone")


if __name__ == "__main__":
    unittest.main()
