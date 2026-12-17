import unittest

from dna.coaching_change import (
    CoachingChangeAssessment,
    CoachingSignal,
    REQUIRED_SIGNAL_CATEGORIES,
    build_coaching_change_report,
)


def complete_signals():
    return tuple(
        CoachingSignal(
            category=category,
            finding=f"Recorded observation for {category}.",
            impact="neutral",
            status="verified",
            source="Test source",
            observed_at="2026-12-17T12:00:00Z",
        )
        for category in REQUIRED_SIGNAL_CATEGORIES
    )


class CoachingChangeTests(unittest.TestCase):
    def test_complete_assessment_is_ready_for_human_review(self):
        report = build_coaching_change_report(CoachingChangeAssessment(
            team="Example Team",
            event="Head coach dismissed",
            event_at="2026-12-10T12:00:00Z",
            signals=complete_signals(),
            comparison_window="Four games before and after",
            sample_size=4,
            opponent_context="Opponent-adjusted comparison supplied",
            market_context="Spread and total supplied as supplemental context",
        ))
        self.assertEqual(report["assessment_status"], "ready_for_human_review")
        self.assertEqual(report["verified_evidence_balance"], "insufficient_verified_directional_evidence")

    def test_missing_categories_block_readiness(self):
        report = build_coaching_change_report(CoachingChangeAssessment(
            team="Example Team",
            event="Head coach dismissed",
            event_at="2026-12-10T12:00:00Z",
            signals=(complete_signals()[0],),
        ))
        self.assertEqual(report["assessment_status"], "incomplete_evidence")
        self.assertIn("player_usage_response", report["coverage"]["missing_categories"])

    def test_positive_and_negative_signals_are_separated(self):
        signals = complete_signals() + (
            CoachingSignal("player_usage_response", "More designed touches.", "positive", "verified",
                           source="Play-by-play chart", observed_at="2026-12-17T12:00:00Z"),
            CoachingSignal("team_performance_before_after", "Offense efficiency declined.", "negative", "projected"),
            CoachingSignal("motivation_and_standings_context", "Morale is not known.", "neutral", "unknown"),
        )
        report = build_coaching_change_report(CoachingChangeAssessment(
            team="Example Team", event="Coordinator replaced",
            event_at="2026-12-10T12:00:00Z", signals=signals,
        ))
        self.assertEqual(len(report["positive_signals"]), 1)
        self.assertEqual(len(report["negative_signals"]), 1)
        self.assertEqual(len(report["explicit_unknowns"]), 1)
        self.assertEqual(report["verified_evidence_balance"], "more_verified_positive_than_negative_signals")

    def test_verified_signal_requires_source(self):
        signal = CoachingSignal("leadership_change", "Coach fired.", "negative", "verified")
        with self.assertRaises(ValueError):
            build_coaching_change_report(CoachingChangeAssessment(
                team="Example Team", event="Head coach dismissed",
                event_at="2026-12-10T12:00:00Z", signals=(signal,),
            ))

    def test_timezone_is_required(self):
        with self.assertRaises(ValueError):
            build_coaching_change_report(CoachingChangeAssessment(
                team="Example Team", event="Head coach dismissed",
                event_at="2026-12-10T12:00:00", signals=(),
            ))

    def test_assumptions_do_not_count_as_verified_evidence(self):
        signals = complete_signals() + (
            CoachingSignal("motivation_and_standings_context", "Players may rally.", "positive", "assumption"),
        )
        report = build_coaching_change_report(CoachingChangeAssessment(
            team="Example Team", event="Head coach dismissed",
            event_at="2026-12-10T12:00:00Z", signals=signals,
        ))
        self.assertEqual(report["verified_evidence_balance"], "insufficient_verified_directional_evidence")


if __name__ == "__main__":
    unittest.main()
