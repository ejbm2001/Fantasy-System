"""Tests for usage-trend and coaching-signal intelligence."""
import unittest
from datetime import datetime, timedelta, timezone

from dna.coaching_usage import (
    CoachingSignal, UsageObservation, analyze_usage_change, assess_coaching_signals,
)
from dna.models import EvidenceRecord, EvidenceStatus


class CoachingUsageTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 15, 20, tzinfo=timezone.utc)

    def evidence(self, key, status=EvidenceStatus.VERIFIED, age_hours=0):
        return EvidenceRecord(key, status, "official/stat feed",
            self.now - timedelta(hours=age_hours), f"Evidence {key}")

    def rows(self, prefix, values, age_hours=0, status=EvidenceStatus.VERIFIED):
        return tuple(UsageObservation(
            "Example Player", "Example Team", f"{prefix}-{i}",
            self.now - timedelta(days=i),
            {"snap_share": value, "route_participation": value,
             "target_share": value, "carries_per_game": value * 10},
            self.evidence(f"{prefix}-{i}", status, age_hours),
        ) for i, value in enumerate(values))

    def test_usage_increase_is_flagged_as_inference_not_fact(self):
        baseline = self.rows("base", [0.40, 0.42])
        recent = self.rows("recent", [0.60, 0.62])
        result = analyze_usage_change(baseline, recent, now=self.now)
        snap = next(item for item in result if item.metric == "snap_share")
        self.assertEqual(snap.direction, "increasing")
        self.assertAlmostEqual(snap.absolute_change, 0.20)
        self.assertEqual(snap.status, EvidenceStatus.INFERRED)
        self.assertTrue(snap.review_required)

    def test_usage_decrease_is_detected(self):
        result = analyze_usage_change(
            self.rows("base", [0.8, 0.82]),
            self.rows("recent", [0.55, 0.57]), now=self.now)
        snap = next(item for item in result if item.metric == "snap_share")
        self.assertEqual(snap.direction, "decreasing")

    def test_stale_or_unknown_usage_is_held(self):
        result = analyze_usage_change(
            self.rows("base", [0.4, 0.42], age_hours=5000),
            self.rows("recent", [0.6, 0.62], age_hours=5000), now=self.now)
        snap = next(item for item in result if item.metric == "snap_share")
        self.assertEqual(snap.status, EvidenceStatus.UNKNOWN)
        self.assertIn("stale usage evidence", snap.reasons)

    def test_insufficient_sample_rejected(self):
        with self.assertRaisesRegex(ValueError, "insufficient games"):
            analyze_usage_change(self.rows("base", [0.4]),
                self.rows("recent", [0.6, 0.62]), now=self.now)

    def test_player_mismatch_rejected(self):
        other = UsageObservation("Other Player", "Example Team", "other", self.now,
            {"snap_share": 0.5}, self.evidence("other"))
        with self.assertRaisesRegex(ValueError, "same player"):
            analyze_usage_change(self.rows("base", [0.4, 0.42]),
                (other, self.rows("recent", [0.6, 0.62])[0]), now=self.now)

    def test_coaching_signal_stays_hypothesis_when_inferred(self):
        signal = CoachingSignal("coach-1", "Example Team", "Offensive coordinator",
            "Changed personnel grouping frequency",
            "May increase slot receiver routes", self.now,
            (self.evidence("coach", EvidenceStatus.INFERRED),))
        result = assess_coaching_signals([signal], now=self.now)
        self.assertEqual(result[0].status, EvidenceStatus.INFERRED)
        self.assertTrue(result[0].review_required)

    def test_conflicting_coaching_evidence_is_held(self):
        signal = CoachingSignal("coach-2", "Example Team", "Head coach",
            "Reported role change", "Possible workload shift", self.now,
            (self.evidence("coach-conflict"),))
        result = assess_coaching_signals([signal], now=self.now,
            conflicted_evidence_ids=["coach-conflict"])
        self.assertEqual(result[0].status, EvidenceStatus.UNKNOWN)

    def test_naive_now_rejected(self):
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            assess_coaching_signals([], now=datetime(2026, 12, 15))


if __name__ == "__main__":
    unittest.main()
