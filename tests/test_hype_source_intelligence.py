from datetime import UTC, datetime, timedelta
import unittest

from app.services.hype_source_intelligence import (
    SourceClaim,
    claim_fingerprint,
    coverage_lift,
    deduplicate_claims,
    score_binary_forecasts,
    score_source_claims,
)


NOW = datetime(2026, 12, 18, 12, tzinfo=UTC)


def make_claim(**overrides):
    values = {
        "publisher_url": "https://www.example.com/story",
        "publisher_name": "Example Sports",
        "author_name": "A. Analyst",
        "subject": "Team A",
        "claim_type": "game_winner",
        "claim_text": "Team A will win",
        "published_at": NOW - timedelta(hours=1),
        "captured_at": NOW,
        "forecast_probability": 0.8,
        "observed_outcome": True,
    }
    values.update(overrides)
    return SourceClaim(**values)


class SourceIntelligenceTests(unittest.TestCase):
    def test_claim_requires_timezone_aware_timestamps(self):
        with self.assertRaises(ValueError):
            make_claim(published_at=datetime(2026, 12, 18, 11))

    def test_claim_rejects_capture_before_publication(self):
        with self.assertRaises(ValueError):
            make_claim(captured_at=NOW - timedelta(hours=2))

    def test_claim_rejects_invalid_probability(self):
        with self.assertRaises(ValueError):
            make_claim(forecast_probability=1.2)

    def test_fingerprint_deduplicates_same_publisher_claim(self):
        first = make_claim()
        duplicate = make_claim(publisher_url="https://example.com/other-path")
        self.assertEqual(claim_fingerprint(first), claim_fingerprint(duplicate))
        self.assertEqual(len(deduplicate_claims([first, duplicate])), 1)

    def test_different_publishers_remain_distinct_for_provenance(self):
        first = make_claim()
        syndicated = make_claim(publisher_url="https://another.example/story")
        self.assertEqual(len(deduplicate_claims([first, syndicated])), 2)

    def test_coverage_lift_flags_only_material_increase(self):
        result = coverage_lift(12, [4, 5, 6, 5, 4])
        self.assertEqual(result["lift"], 2.4)
        self.assertTrue(result["elevated"])

    def test_coverage_without_baseline_is_not_scored(self):
        result = coverage_lift(20, [])
        self.assertEqual(result["status"], "insufficient_baseline")
        self.assertFalse(result["elevated"])

    def test_small_sample_is_not_labeled_reliable_or_unreliable(self):
        score = score_binary_forecasts([0.9, 0.1], [True, False], minimum_sample=20)
        self.assertEqual(score.status, "insufficient_sample")
        self.assertEqual(score.sample_size, 2)

    def test_brier_and_baseline_comparison(self):
        score = score_binary_forecasts(
            [0.9, 0.1, 0.8],
            [True, False, True],
            baseline_probabilities=[0.6, 0.4, 0.6],
            minimum_sample=3,
        )
        self.assertEqual(score.status, "measured")
        self.assertLess(score.brier_score, score.baseline_brier_score)
        self.assertGreater(score.brier_improvement, 0)

    def test_mismatched_baseline_is_rejected(self):
        with self.assertRaises(ValueError):
            score_binary_forecasts([0.5], [True], baseline_probabilities=[])

    def test_source_scoring_separates_claim_types(self):
        claims = [
            make_claim(claim_type="game_winner"),
            make_claim(claim_type="player_projection"),
        ]
        score = score_source_claims(claims, claim_type="game_winner", minimum_sample=2)
        self.assertEqual(score.sample_size, 1)
        self.assertEqual(score.status, "insufficient_sample")


if __name__ == "__main__":
    unittest.main()
