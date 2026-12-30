import unittest

from dna.contextual_intelligence import (
    ContextSignal,
    FootballContextAssessment,
    REQUIRED_CONTEXT_CATEGORIES,
    build_context_report,
)
from dna.intelligence import Recommendation, build_decision_report


def complete_context(kind):
    signals = tuple(
        ContextSignal(
            category=category,
            finding=f"Observed {category}.",
            impact="neutral",
            status="verified",
            source="Test source",
            observed_at="2026-12-17T12:00:00Z",
        )
        for category in REQUIRED_CONTEXT_CATEGORIES[kind]
    )
    return FootballContextAssessment(
        kind=kind,
        subject="Example Team / Player",
        event=f"{kind} review",
        event_at="2026-12-17T12:00:00Z",
        signals=signals,
        impacted_entities=("RB1", "WR2") if kind == "injury_domino" else (),
        comparison_window="Last four games",
        sample_size=4,
    )


class ContextualIntelligenceTests(unittest.TestCase):
    def test_each_context_domain_has_required_evidence_coverage(self):
        for kind in REQUIRED_CONTEXT_CATEGORIES:
            with self.subTest(kind=kind):
                report = build_context_report(complete_context(kind))
                self.assertEqual(report["assessment_status"], "ready_for_human_review")
                self.assertEqual(report["coverage"]["missing_categories"], [])

    def test_injury_cascade_keeps_impacted_players_visible(self):
        report = build_context_report(complete_context("injury_domino"))
        self.assertEqual(report["impacted_entities"], ["RB1", "WR2"])
        self.assertIn("Injury impact must be traced", report["guardrails"][3])

    def test_divisional_sweep_is_not_treated_as_inevitable_regression(self):
        report = build_context_report(complete_context("divisional_pattern"))
        self.assertTrue(any("Divisional sweeps are possible" in x for x in report["guardrails"]))

    def test_unknowns_and_directional_signals_are_separated(self):
        assessment = complete_context("player_usage")
        signals = assessment.signals + (
            ContextSignal("snap_and_route_share", "Routes increased.", "positive", "verified",
                          source="Charting", observed_at="2026-12-17T12:00:00Z"),
            ContextSignal("targets_carries_and_touch_share", "Touch share may decline.", "negative", "projected"),
            ContextSignal("availability_and_health", "Practice status not confirmed.", "neutral", "unknown"),
        )
        report = build_context_report(FootballContextAssessment(
            kind=assessment.kind, subject=assessment.subject, event=assessment.event,
            event_at=assessment.event_at, signals=signals,
        ))
        self.assertEqual(len(report["positive_signals"]), 1)
        self.assertEqual(len(report["negative_signals"]), 1)
        self.assertEqual(len(report["explicit_unknowns"]), 1)

    def test_missing_context_evidence_blocks_main_decision_readiness(self):
        incomplete = FootballContextAssessment(
            kind="game_script",
            subject="Example Team",
            event="Matchup review",
            event_at="2026-12-17T12:00:00Z",
            signals=(),
        )
        recommendation = Recommendation(
            player="Example Player",
            action="Start",
            rationale="Test",
            evidence=(),
            context_assessments=(incomplete,),
        )
        report = build_decision_report(recommendation)
        self.assertEqual(report["decision_status"], "incomplete_evidence")
        self.assertIn("game_script:spread_and_game_total_context", report["coverage"]["missing_categories"])

    def test_verified_context_signal_requires_source(self):
        bad = ContextSignal("snap_and_route_share", "Routes rose.", "positive", "verified")
        with self.assertRaises(ValueError):
            build_context_report(FootballContextAssessment(
                kind="player_usage", subject="Player", event="Usage review",
                event_at="2026-12-17T12:00:00Z", signals=(bad,),
            ))

    def test_context_timestamp_must_be_timezone_aware(self):
        with self.assertRaises(ValueError):
            build_context_report(FootballContextAssessment(
                kind="injury_domino", subject="Team", event="Injury",
                event_at="2026-12-17T12:00:00", signals=(),
            ))


if __name__ == "__main__":
    unittest.main()
