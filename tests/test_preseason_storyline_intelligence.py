from datetime import UTC, datetime, timedelta
import unittest

from app.services.preseason_storyline_intelligence import (
    StorylineEvidence, assess_team_dominance, deduplicate_storylines, storyline_fingerprint,
)

AS_OF = datetime(2027, 8, 1, tzinfo=UTC)


def item(category="quarterback", **overrides):
    values = {
        "team": "Team A", "category": category, "source_name": "Example Sports",
        "source_url": "https://www.example.com/story", "author_name": "Reporter",
        "evidence_type": "verified_fact", "direction": 1.0, "strength": 1.0,
        "source_reliability": 1.0, "published_at": AS_OF - timedelta(days=1),
        "captured_at": AS_OF, "summary": f"Evidence about {category}",
    }
    values.update(overrides)
    return StorylineEvidence(**values)


class PreseasonStorylineTests(unittest.TestCase):
    def test_rejects_unknown_category(self):
        with self.assertRaises(ValueError):
            item(category="media_hype")

    def test_rejects_naive_timestamp(self):
        with self.assertRaises(ValueError):
            item(published_at=datetime(2027, 7, 31))

    def test_rejects_invalid_source_url(self):
        with self.assertRaises(ValueError):
            item(source_url="not-a-url")

    def test_rejects_invalid_direction(self):
        with self.assertRaises(ValueError):
            item(direction=1.5)

    def test_deduplicates_exact_same_publisher_claim(self):
        first = item()
        duplicate = item(source_url="https://www.example.com/another-path")
        self.assertEqual(storyline_fingerprint(first), storyline_fingerprint(duplicate))
        self.assertEqual(len(deduplicate_storylines([first, duplicate])), 1)

    def test_keeps_different_publishers_for_provenance(self):
        self.assertEqual(len(deduplicate_storylines([
            item(), item(source_url="https://other.example/story")
        ])), 2)

    def test_future_evidence_is_excluded_to_prevent_leakage(self):
        future = item(published_at=AS_OF + timedelta(seconds=1), captured_at=AS_OF + timedelta(days=1))
        result = assess_team_dominance("Team A", [future], as_of=AS_OF)
        self.assertEqual(result.evidence_count, 0)
        self.assertIsNone(result.evidence_score)

    def test_wrong_team_is_excluded(self):
        result = assess_team_dominance("Team B", [item()], as_of=AS_OF)
        self.assertEqual(result.evidence_count, 0)

    def test_insufficient_evidence_is_not_confident(self):
        result = assess_team_dominance("Team A", [item()], as_of=AS_OF)
        self.assertEqual(result.confidence, "insufficient_evidence")

    def test_positive_evidence_produces_index_not_probability(self):
        categories = [
            "quarterback", "coaching", "offensive_line", "defensive_strength",
            "skill_position", "roster_depth", "health", "schedule",
        ]
        evidence = [item(category=category) for category in categories]
        result = assess_team_dominance("Team A", evidence, as_of=AS_OF, hype_index=0.9)
        self.assertEqual(result.evidence_score, 1.0)
        self.assertEqual(result.confidence, "moderate")
        self.assertAlmostEqual(result.hype_gap, -0.1)
        self.assertTrue(any("not a win" in note for note in result.limitations))

    def test_rumor_has_less_weight_than_verified_fact(self):
        result = assess_team_dominance("Team A", [
            item(direction=1.0),
            item(source_url="https://rumor.example/story", evidence_type="rumor", direction=-1.0),
        ], as_of=AS_OF)
        self.assertLess(result.category_scores["quarterback"], 1.0)

    def test_rejects_naive_as_of(self):
        with self.assertRaises(ValueError):
            assess_team_dominance("Team A", [], as_of=datetime(2027, 8, 1))


if __name__ == "__main__":
    unittest.main()
