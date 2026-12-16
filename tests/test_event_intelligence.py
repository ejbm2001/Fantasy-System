"""Tests for evidence-gated event assessment and opportunity triage."""
import unittest
from datetime import datetime, timedelta, timezone

from dna.data_ingestion import IngestionConflict
from dna.event_intelligence import assess_events, prioritize_opportunities
from dna.models import (
    EventKind, EvidenceRecord, EvidenceStatus, NFLSignal, OpportunityCandidate,
)


class EventIntelligenceTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 15, 20, tzinfo=timezone.utc)
        self.evidence = {
            "official": EvidenceRecord("official", EvidenceStatus.VERIFIED,
                "league report", self.now, "Player is inactive."),
            "depth": EvidenceRecord("depth", EvidenceStatus.VERIFIED,
                "team depth chart", self.now - timedelta(minutes=5),
                "Backup is listed next."),
            "hypothesis": EvidenceRecord("hypothesis", EvidenceStatus.INFERRED,
                "usage review", self.now, "Backup may receive more work."),
            "inferred-alt": EvidenceRecord("inferred-alt", EvidenceStatus.INFERRED,\n                "separate analysis", self.now, "Separate role hypothesis."),\n            "stale": EvidenceRecord("stale", EvidenceStatus.VERIFIED,
                "old report", self.now - timedelta(days=3), "Old status."),
        }
        self.signal = NFLSignal("evt-1", EventKind.INJURY, "Starter",
            "Example", self.now, ("official",))

    def candidate(self, keys, name):
        return OpportunityCandidate("evt-1", EventKind.INJURY, name, "Example",
            "replacement", "Potential workload change.",
            tuple(self.evidence[key] for key in keys))

    def test_verified_event_assessment(self):
        result = assess_events([self.signal], self.evidence, now=self.now)
        self.assertEqual(result[0].status, EvidenceStatus.VERIFIED)
        self.assertTrue(result[0].actionable_for_candidate_generation)

    def test_conflict_blocks_event_promotion(self):
        conflict = IngestionConflict("key", ("official", "hypothesis"),
            ("Player is inactive.", "Player is active."))
        result = assess_events([self.signal], self.evidence, [conflict], now=self.now)
        self.assertEqual(result[0].status, EvidenceStatus.UNKNOWN)
        self.assertFalse(result[0].actionable_for_candidate_generation)

    def test_stale_evidence_blocks_event_promotion(self):
        stale_signal = NFLSignal("evt-old", EventKind.INJURY, "Starter",
            "Example", self.now - timedelta(days=3), ("stale",))
        result = assess_events([stale_signal], self.evidence, now=self.now)
        self.assertEqual(result[0].status, EvidenceStatus.UNKNOWN)

    def test_missing_evidence_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "missing evidence"):
            assess_events([self.signal], {}, now=self.now)

    def test_prioritization_orders_evidence_and_holds_conflicts(self):
        candidates = [
            self.candidate(("hypothesis",), "Exploratory"),
            self.candidate(("official", "depth"), "Strong"),
            self.candidate(("stale",), "Stale"),
            self.candidate(("inferred-alt",), "Conflict"),
        ]
        conflict = IngestionConflict("key", ("hypothesis",),
            ("Backup may receive more work.", "Backup will not receive more work."))
        result = prioritize_opportunities(candidates, now=self.now,
            max_age=timedelta(hours=24), conflicts=[conflict])
        self.assertEqual([item.candidate.player_name for item in result],
            ["Strong", "Conflict", "Exploratory", "Stale"])
        self.assertEqual(result[0].priority_tier, "priority_review")
        self.assertEqual(result[1].priority_tier, "hold")
        self.assertTrue(result[1].review_required)
        self.assertEqual(result[2].priority_tier, "exploratory")
        self.assertEqual(result[3].priority_tier, "hold")

    def test_naive_clock_rejected(self):
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            assess_events([self.signal], self.evidence,
                now=datetime(2026, 12, 15))


if __name__ == "__main__":
    unittest.main()
