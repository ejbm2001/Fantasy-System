import unittest

from dna.event_intelligence import FootballEvent, build_event_intake_report
from dna.intelligence import Recommendation, build_decision_report


def event(**overrides):
    values = dict(
        event_id="evt-1",
        event_type="injury",
        subject_id="player-1",
        subject_name="Starting tackle",
        team="Example",
        headline="Starting tackle listed questionable",
        status="verified",
        severity="high",
        source="Official team injury report",
        source_event_id="provider-123",
        observed_at="2026-12-17T11:00:00Z",
        received_at="2026-12-17T11:05:00Z",
        effective_at="2026-12-17T18:00:00Z",
        affected_entities=("QB1", "RB1", "WR1"),
        payload=(("status", "questionable"),),
        confidence=0.95,
    )
    values.update(overrides)
    return FootballEvent(**values)


class FootballEventIntelligenceTests(unittest.TestCase):
    def test_injury_event_routes_to_cascade_and_lineup_safety(self):
        report = build_event_intake_report((event(),), as_of="2026-12-17T12:00:00Z")
        routes = report["routed_events"][0]["refresh_modules"]
        self.assertIn("player_team_cascade", routes)
        self.assertIn("lineup_safety", routes)
        self.assertEqual(report["intake_status"], "ready_for_downstream_review")

    def test_duplicate_provider_delivery_is_idempotent(self):
        first = event()
        retry = event(received_at="2026-12-17T11:09:00Z")
        report = build_event_intake_report((first, retry), as_of="2026-12-17T12:00:00Z")
        self.assertEqual(report["accepted_event_count"], 1)
        self.assertEqual(report["duplicate_event_ids"], ["evt-1"])

    def test_conflicting_reuse_of_event_id_is_not_silently_overwritten(self):
        report = build_event_intake_report(
            (event(), event(headline="Starting tackle ruled out")),
            as_of="2026-12-17T12:00:00Z",
        )
        self.assertEqual(len(report["conflicts"]), 1)
        self.assertEqual(report["intake_status"], "needs_conflict_resolution")

    def test_stale_event_requires_freshness_review(self):
        report = build_event_intake_report(
            (event(observed_at="2026-12-17T05:00:00Z"),),
            as_of="2026-12-17T12:00:00Z",
            stale_after_minutes=180,
        )
        self.assertEqual(report["stale_event_ids"], ["evt-1"])
        self.assertEqual(report["intake_status"], "needs_freshness_review")

    def test_future_dated_event_requires_review(self):
        report = build_event_intake_report(
            (event(observed_at="2026-12-17T13:00:00Z"),),
            as_of="2026-12-17T12:00:00Z",
        )
        self.assertEqual(report["future_dated_event_ids"], ["evt-1"])

    def test_unverified_high_severity_event_requires_human_confirmation(self):
        report = build_event_intake_report(
            (event(status="projected"),), as_of="2026-12-17T12:00:00Z"
        )
        self.assertTrue(report["routed_events"][0]["requires_human_confirmation"])

    def test_verified_event_requires_source(self):
        with self.assertRaises(ValueError):
            build_event_intake_report(
                (event(source=""),), as_of="2026-12-17T12:00:00Z"
            )

    def test_timezone_is_required(self):
        with self.assertRaises(ValueError):
            build_event_intake_report(
                (event(observed_at="2026-12-17T11:00:00"),),
                as_of="2026-12-17T12:00:00Z",
            )

    def test_invalid_confidence_is_rejected(self):
        with self.assertRaises(ValueError):
            build_event_intake_report(
                (event(confidence=1.1),), as_of="2026-12-17T12:00:00Z"
            )

    def test_decision_report_blocks_on_conflicting_event_intake(self):
        report = build_decision_report(Recommendation(
            player="Example Player",
            action="Start",
            rationale="Event conflict test",
            evidence=(),
            football_events=(event(), event(headline="Conflicting report")),
            event_intake_as_of="2026-12-17T12:00:00Z",
        ))
        self.assertEqual(report["decision_status"], "incomplete_evidence")
        self.assertEqual(
            report["football_event_intake"]["intake_status"],
            "needs_conflict_resolution",
        )

    def test_events_require_as_of_time_in_decision_report(self):
        with self.assertRaises(ValueError):
            build_decision_report(Recommendation(
                player="Example Player", action="Start", rationale="Missing as-of",
                evidence=(), football_events=(event(),),
            ))


if __name__ == "__main__":
    unittest.main()
