"""Tests for usage-trend and coaching-signal intelligence."""
import unittest
from datetime import UTC, datetime, timedelta

from dna.coaching_usage import (
    CoachingSignal, UsageObservation, analyze_usage_change, assess_coaching_signals,
)
from dna.models import EvidenceRecord, EvidenceStatus


class CoachingUsageTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 15, 20, tzinfo=UTC)

    def evidence(self, key, status=EvidenceStatus.VERIFIED, age_hours=0):
        retrieved = self.now - timedelta(hours=age_hours)
        return EvidenceRecord(key, status, "official/stat feed",
            retrieved, f"Evidence {key}", observed_at=retrieved - timedelta(minutes=5))

    def rows(self, prefix, values, age_hours=0, status=EvidenceStatus.VERIFIED):
        return tuple(UsageObservation(
            "Example Player", "Example Team", f"{prefix}-{i}",
            self.now - timedelta(days=(i + (10 if prefix == "base" else 1))),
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
        self.assertIn("stale source-observed usage evidence", snap.reasons)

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


    def test_duplicate_game_across_windows_rejected(self):
        baseline = self.rows("base", [0.4, 0.42])
        recent = list(self.rows("recent", [0.6, 0.62]))
        recent[0] = UsageObservation("Example Player", "Example Team",
            baseline[0].game_id, self.now - timedelta(days=1),
            recent[0].metrics, recent[0].evidence)
        with self.assertRaisesRegex(ValueError, "across usage windows"):
            analyze_usage_change(baseline, recent, now=self.now)

    def test_overlapping_or_reversed_windows_rejected(self):
        baseline = self.rows("base", [0.4, 0.42])
        recent = self.rows("recent", [0.6, 0.62])
        overlapping = (recent[0], UsageObservation("Example Player", "Example Team",
            "recent-extra", self.now - timedelta(days=20),
            recent[1].metrics, recent[1].evidence))
        with self.assertRaisesRegex(ValueError, "strictly before"):
            analyze_usage_change(baseline, overlapping, now=self.now)

    def test_non_overlapping_metric_sets_rejected(self):
        baseline = tuple(UsageObservation("Example Player", "Example Team",
            f"b-{i}", self.now - timedelta(days=10+i),
            {"snap_share": 0.4}, self.evidence(f"b-{i}")) for i in range(2))
        recent = tuple(UsageObservation("Example Player", "Example Team",
            f"r-{i}", self.now - timedelta(days=1+i),
            {"targets_per_game": 4.0}, self.evidence(f"r-{i}")) for i in range(2))
        with self.assertRaisesRegex(ValueError, "share at least one metric"):
            analyze_usage_change(baseline, recent, now=self.now)

    def test_future_retrieval_evidence_is_held(self):
        baseline = list(self.rows("base", [0.4, 0.42]))
        recent = list(self.rows("recent", [0.6, 0.62]))
        row = recent[0]
        future_evidence = EvidenceRecord("future", EvidenceStatus.VERIFIED,
            "official/stat feed", self.now + timedelta(minutes=1), "Future retrieval",
            observed_at=self.now)
        recent[0] = UsageObservation(row.player_name, row.team, row.game_id,
            row.occurred_at, row.metrics, future_evidence)
        result = analyze_usage_change(baseline, recent, now=self.now)
        snap = next(item for item in result if item.metric == "snap_share")
        self.assertEqual(snap.status, EvidenceStatus.UNKNOWN)
        self.assertIn("future-dated usage evidence", snap.reasons)

    def test_future_game_observation_rejected(self):
        baseline = self.rows("base", [0.4, 0.42])
        recent = list(self.rows("recent", [0.6, 0.62]))
        row = recent[0]
        recent[0] = UsageObservation(row.player_name, row.team, row.game_id,
            self.now + timedelta(minutes=1), row.metrics, row.evidence)
        with self.assertRaisesRegex(ValueError, "cannot occur in the future"):
            analyze_usage_change(baseline, recent, now=self.now)

    def test_recently_retrieved_old_coaching_observation_is_held(self):
        evidence = EvidenceRecord(
            "old-coaching", EvidenceStatus.VERIFIED, "official/coaching feed",
            self.now, "Recently retrieved old source record",
            observed_at=self.now - timedelta(days=40))
        signal = CoachingSignal("coach-old", "Example Team", "Head coach",
            "Reported personnel change", "Possible usage effect",
            self.now - timedelta(days=40), (evidence,))
        result = assess_coaching_signals([signal], now=self.now)
        self.assertEqual(result[0].status, EvidenceStatus.UNKNOWN)
        self.assertIn("stale source-observed coaching evidence", result[0].reasons)

    def test_coaching_evidence_without_source_observation_is_held(self):
        evidence = EvidenceRecord(
            "missing-observed", EvidenceStatus.VERIFIED, "official/coaching feed",
            self.now, "No source observation timestamp", observed_at=None)
        signal = CoachingSignal("coach-missing", "Example Team", "Head coach",
            "Reported personnel change", "Possible usage effect",
            self.now, (evidence,))
        result = assess_coaching_signals([signal], now=self.now)
        self.assertEqual(result[0].status, EvidenceStatus.UNKNOWN)
        self.assertIn("missing source-observation timestamp", result[0].reasons)

    def test_future_coaching_signal_timestamp_is_held(self):
        evidence = EvidenceRecord(
            "future-coaching", EvidenceStatus.VERIFIED, "official/coaching feed",
            self.now + timedelta(minutes=2), "Future source record",
            observed_at=self.now + timedelta(minutes=1))
        signal = CoachingSignal("coach-future", "Example Team", "Head coach",
            "Reported personnel change", "Possible usage effect",
            self.now + timedelta(minutes=1), (evidence,))
        result = assess_coaching_signals([signal], now=self.now)
        self.assertEqual(result[0].status, EvidenceStatus.UNKNOWN)
        self.assertIn("future-dated coaching evidence", result[0].reasons)

    def test_naive_now_rejected(self):
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            assess_coaching_signals([], now=datetime(2026, 12, 15))


if __name__ == "__main__":
    unittest.main()
