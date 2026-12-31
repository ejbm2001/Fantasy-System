import unittest

from dna.season_context_signals import build_playcaller_context_features


class PlaycallerContextFeatureTests(unittest.TestCase):
    def _build(self, **overrides):
        values = {
            "previous_playcaller_id": "caller-a",
            "current_playcaller_id": "caller-a",
            "previous_tendencies": {"pass_rate_over_expected": 0.04, "no_huddle_rate": 0.12},
            "current_tendencies": {"pass_rate_over_expected": 0.07, "no_huddle_rate": 0.10},
            "previous_observed_at": "2025-12-01T12:00:00+00:00",
            "current_observed_at": "2026-12-01T12:00:00+00:00",
            "forecast_cutoff": "2026-12-10T12:00:00+00:00",
        }
        values.update(overrides)
        return build_playcaller_context_features(**values)

    def test_same_playcaller_exposes_prior_tendencies_and_deltas(self):
        result = self._build()
        self.assertTrue(result["same_playcaller"])
        self.assertAlmostEqual(result["tendency_deltas"]["pass_rate_over_expected"], 0.03)
        self.assertAlmostEqual(result["tendency_deltas"]["no_huddle_rate"], -0.02)

    def test_new_playcaller_does_not_inherit_prior_team_tendencies(self):
        result = self._build(current_playcaller_id="caller-b")
        self.assertTrue(result["playcaller_changed"])
        self.assertNotIn("prior_tendencies", result)
        self.assertEqual(result["tendency_deltas"], {})

    def test_future_or_undated_evidence_is_excluded(self):
        result = self._build(previous_observed_at="2026-12-11T12:00:00+00:00")
        self.assertFalse(result["previous_tendencies_eligible"])
        self.assertNotIn("prior_tendencies", result)

    def test_current_tendency_after_cutoff_is_not_used_for_delta(self):
        result = self._build(current_observed_at="2026-12-11T12:00:00+00:00")
        self.assertEqual(result["tendency_deltas"], {})

    def test_naive_timestamps_are_rejected(self):
        result = self._build(previous_observed_at="2025-12-01T12:00:00")
        self.assertFalse(result["previous_tendencies_eligible"])

    def test_non_finite_and_boolean_tendencies_are_ignored(self):
        result = self._build(
            previous_tendencies={"valid": 0.2, "bad": float("nan"), "flag": True},
            current_tendencies={"valid": 0.3, "bad": 0.4, "flag": 0.8},
        )
        self.assertEqual(set(result["tendency_deltas"]), {"valid"})
        self.assertAlmostEqual(result["tendency_deltas"]["valid"], 0.1)


if __name__ == "__main__":
    unittest.main()
