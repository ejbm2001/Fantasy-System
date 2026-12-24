import unittest

from dna.competitive_urgency import (
    CompetitiveContext,
    InjuryReadiness,
    assess_competitive_urgency,
)


class CompetitiveUrgencyTests(unittest.TestCase):
    def test_must_win_context_increases_estimate_from_supplied_baseline(self):
        result = assess_competitive_urgency(
            CompetitiveContext(
                must_win=True, division_swing=True, seeding_swing=True,
                elimination_risk=True, clinched_playoffs=False,
                seed_locked=False, next_opponent_importance=0.2,
            ),
            InjuryReadiness(
                baseline_play_probability=0.5, medical_clearance=True,
                injury_severity=0.2,
            ),
        )
        self.assertGreater(result.estimated_play_probability, 0.5)
        self.assertEqual(result.probability_label, "heuristic_adjustment_uncalibrated")

    def test_clinched_and_important_next_game_raise_preservation_pressure(self):
        result = assess_competitive_urgency(
            CompetitiveContext(
                must_win=False, division_swing=False, seeding_swing=False,
                elimination_risk=False, clinched_playoffs=True,
                seed_locked=True, next_opponent_importance=1.0,
            ),
            InjuryReadiness(
                baseline_play_probability=0.5, medical_clearance=True,
                injury_severity=0.5,
            ),
        )
        self.assertLess(result.estimated_play_probability, 0.5)
        self.assertGreater(result.preservation_pressure_score, result.competitive_urgency_score)

    def test_competitive_urgency_never_overrides_explicit_non_clearance(self):
        result = assess_competitive_urgency(
            CompetitiveContext(must_win=True, division_swing=True, elimination_risk=True),
            InjuryReadiness(baseline_play_probability=0.8, medical_clearance=False),
        )
        self.assertIsNone(result.estimated_play_probability)
        self.assertEqual(result.medical_gate, "not_cleared")
        self.assertEqual(result.probability_label, "unavailable")

    def test_unknown_clearance_does_not_emit_probability(self):
        result = assess_competitive_urgency(
            CompetitiveContext(must_win=True),
            InjuryReadiness(baseline_play_probability=0.6, medical_clearance=None),
        )
        self.assertIsNone(result.estimated_play_probability)
        self.assertEqual(result.medical_gate, "unknown")

    def test_missing_baseline_does_not_invent_probability(self):
        result = assess_competitive_urgency(
            CompetitiveContext(must_win=True),
            InjuryReadiness(medical_clearance=True),
        )
        self.assertIsNone(result.estimated_play_probability)

    def test_probability_adjustment_is_capped(self):
        result = assess_competitive_urgency(
            CompetitiveContext(
                must_win=True, division_swing=True, seeding_swing=True,
                elimination_risk=True, next_opponent_importance=0.0,
            ),
            InjuryReadiness(
                baseline_play_probability=0.95, medical_clearance=True,
                injury_severity=0.0,
            ),
        )
        self.assertLessEqual(result.probability_adjustment, 0.12)
        self.assertLessEqual(result.estimated_play_probability, 1.0)

    def test_invalid_probability_inputs_are_rejected(self):
        with self.assertRaises(ValueError):
            assess_competitive_urgency(
                CompetitiveContext(),
                InjuryReadiness(baseline_play_probability=1.2),
            )
        with self.assertRaises(ValueError):
            assess_competitive_urgency(
                CompetitiveContext(next_opponent_importance=-0.1),
                InjuryReadiness(),
            )


if __name__ == "__main__":
    unittest.main()
