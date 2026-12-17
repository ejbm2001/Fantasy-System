import unittest

from dna.provider_reliability import (
    ProviderObservation, ProviderProfile, build_provider_reliability_report,
)


AS_OF = "2026-12-17T13:00:00Z"


def profile(provider_id, group=None, reliability=0.9, enabled=True):
    return ProviderProfile(provider_id, provider_id.upper(), reliability,
                           group or provider_id, enabled)


def observation(obs_id, provider_id, value="questionable", **overrides):
    fields = dict(
        observation_id=obs_id, fact_key="availability", subject_id="player-42",
        value=value, provider_id=provider_id, source_url="https://source.example/report",
        status="verified", observed_at="2026-12-17T12:30:00Z",
        received_at="2026-12-17T12:35:00Z", confidence=0.95,
    )
    fields.update(overrides)
    return ProviderObservation(**fields)


class ProviderReliabilityTests(unittest.TestCase):
    def test_independent_agreement_is_corroborated(self):
        report = build_provider_reliability_report(
            (profile("a"), profile("b")),
            (observation("1", "a"), observation("2", "b")),
            as_of=AS_OF,
        )
        self.assertEqual(report["report_status"], "ready_for_downstream_review")
        self.assertTrue(report["facts"][0]["corroborated"])

    def test_two_brands_in_same_independence_group_count_once(self):
        report = build_provider_reliability_report(
            (profile("a", "same-owner"), profile("b", "same-owner")),
            (observation("1", "a"), observation("2", "b")),
            as_of=AS_OF,
        )
        self.assertEqual(report["report_status"], "needs_corroboration")

    def test_conflicting_verified_reports_are_never_silently_resolved(self):
        report = build_provider_reliability_report(
            (profile("a"), profile("b")),
            (observation("1", "a", "questionable"),
             observation("2", "b", "out")),
            as_of=AS_OF,
        )
        self.assertEqual(report["report_status"], "needs_conflict_resolution")
        self.assertEqual(len(report["conflicts"]), 1)

    def test_projected_reports_do_not_count_as_verified_corroboration(self):
        report = build_provider_reliability_report(
            (profile("a"), profile("b")),
            (observation("1", "a"), observation("2", "b", status="projected")),
            as_of=AS_OF,
        )
        self.assertEqual(report["report_status"], "needs_corroboration")

    def test_stale_observations_are_excluded(self):
        report = build_provider_reliability_report(
            (profile("a"), profile("b")),
            (observation("1", "a", observed_at="2026-12-17T08:00:00Z"),
             observation("2", "b", observed_at="2026-12-17T08:00:00Z")),
            as_of=AS_OF,
        )
        self.assertEqual(report["report_status"], "needs_freshness_review")
        self.assertEqual(len(report["facts"]), 0)

    def test_unknown_provider_is_rejected(self):
        report = build_provider_reliability_report(
            (profile("a"),), (observation("1", "unregistered"),), as_of=AS_OF
        )
        self.assertEqual(report["rejected_observations"][0]["reason"],
                         "unknown_or_disabled_provider")

    def test_duplicate_observation_id_is_rejected(self):
        row = observation("1", "a")
        report = build_provider_reliability_report(
            (profile("a"),), (row, row), as_of=AS_OF
        )
        self.assertEqual(len(report["rejected_observations"]), 1)

    def test_provider_reliability_bounds_are_enforced(self):
        with self.assertRaises(ValueError):
            build_provider_reliability_report(
                (profile("a", reliability=1.5),), (), as_of=AS_OF
            )

    def test_timezone_is_mandatory(self):
        with self.assertRaises(ValueError):
            build_provider_reliability_report(
                (profile("a"),),
                (observation("1", "a", observed_at="2026-12-17T12:30:00"),),
                as_of=AS_OF,
            )

    def test_future_reports_are_excluded(self):
        report = build_provider_reliability_report(
            (profile("a"),),
            (observation("1", "a", observed_at="2026-12-17T14:00:00Z"),),
            as_of=AS_OF,
        )
        self.assertEqual(report["report_status"], "needs_freshness_review")
        self.assertEqual(report["future_dated_observation_ids"], ["1"])

    def test_confidence_is_not_invented_when_missing(self):
        report = build_provider_reliability_report(
            (profile("a"), profile("b")),
            (observation("1", "a", confidence=None),
             observation("2", "b", confidence=None)),
            as_of=AS_OF,
        )
        self.assertEqual(report["facts"][0]["support"][0]["configured_weighted_support"],
                         1.8)

    def test_disabled_provider_cannot_contribute(self):
        report = build_provider_reliability_report(
            (profile("a", enabled=False),),
            (observation("1", "a"),), as_of=AS_OF
        )
        self.assertEqual(report["facts"], [])
        self.assertEqual(report["report_status"], "ready_for_downstream_review")


    def test_decision_report_blocks_on_provider_conflict(self):
        from dna.intelligence import Recommendation, build_decision_report
        report = build_decision_report(Recommendation(
            player="Example Player", action="Start", rationale="Provider conflict",
            evidence=(),
            provider_profiles=(profile("a"), profile("b")),
            provider_observations=(observation("1", "a", "questionable"),
                                  observation("2", "b", "out")),
            provider_as_of=AS_OF,
        ))
        self.assertEqual(report["decision_status"], "incomplete_evidence")
        self.assertEqual(report["provider_reliability"]["report_status"],
                         "needs_conflict_resolution")


if __name__ == "__main__":
    unittest.main()
