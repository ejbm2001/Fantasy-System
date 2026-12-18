import unittest

from dna.intelligence import Recommendation, build_decision_report
from dna.team_storyline import (
    TEAM_STORYLINE_CATEGORIES,
    TeamStorylineAssessment,
    TeamStorylineSignal,
    build_team_storyline_cohort_report,
    build_team_storyline_report,
)


CUTOFF = "2026-09-01T00:00:00Z"


def complete_signals():
    return tuple(
        TeamStorylineSignal(
            category=category,
            finding=f"Preseason evidence for {category}.",
            impact="neutral",
            status="verified",
            source="Authorized test source",
            observed_at="2026-08-20T12:00:00Z",
            available_at="2026-08-20T12:05:00Z",
        )
        for category in TEAM_STORYLINE_CATEGORIES
    )


def assessment(team_id="KC", signals=None):
    return TeamStorylineAssessment(
        team_id=team_id,
        team_name=f"Team {team_id}",
        season=2026,
        preseason_cutoff=CUTOFF,
        signals=complete_signals() if signals is None else signals,
    )


class TeamStorylineTests(unittest.TestCase):
    def test_complete_preseason_assessment_is_ready_but_not_a_dominance_prediction(self):
        report = build_team_storyline_report(assessment())
        self.assertEqual(report["assessment_status"], "ready_for_human_review")
        self.assertEqual(report["dominance_forecast_status"], "not_calibrated")
        self.assertEqual(report["coverage"]["missing_categories"], [])

    def test_missing_storyline_categories_block_readiness(self):
        report = build_team_storyline_report(assessment(signals=complete_signals()[:2]))
        self.assertEqual(report["assessment_status"], "incomplete_evidence")
        self.assertIn(
            "offensive_line_quality_and_depth",
            report["coverage"]["missing_categories"],
        )

    def test_future_observation_is_rejected_as_lookahead(self):
        signals = complete_signals() + (
            TeamStorylineSignal(
                "quarterback_stability_and_development",
                "A midseason quarterback change occurred.",
                "positive",
                "verified",
                source="Later report",
                observed_at="2026-10-15T12:00:00Z",
                available_at="2026-10-15T12:01:00Z",
            ),
        )
        with self.assertRaisesRegex(ValueError, "after the preseason cutoff"):
            build_team_storyline_report(assessment(signals=signals))

    def test_retrieval_after_cutoff_is_rejected_even_if_observation_predates_cutoff(self):
        signals = complete_signals() + (
            TeamStorylineSignal(
                "coaching_and_scheme_continuity",
                "Old event was first reported after cutoff.",
                "positive",
                "verified",
                source="Delayed report",
                observed_at="2026-08-01T12:00:00Z",
                available_at="2026-09-02T12:00:00Z",
            ),
        )
        with self.assertRaisesRegex(ValueError, "not available by the preseason cutoff"):
            build_team_storyline_report(assessment(signals=signals))

    def test_verified_signals_require_sources_and_timezone_aware_timestamps(self):
        bad_source = TeamStorylineSignal(
            "quarterback_stability_and_development",
            "Quarterback is healthy.",
            "positive",
            "verified",
            observed_at="2026-08-20T12:00:00Z",
            available_at="2026-08-20T12:05:00Z",
        )
        with self.assertRaisesRegex(ValueError, "source"):
            build_team_storyline_report(assessment(signals=(bad_source,)))
        bad_time = TeamStorylineSignal(
            "quarterback_stability_and_development",
            "Quarterback is healthy.",
            "positive",
            "verified",
            source="Test",
            observed_at="2026-08-20T12:00:00",
            available_at="2026-08-20T12:05:00Z",
        )
        with self.assertRaisesRegex(ValueError, "timezone"):
            build_team_storyline_report(assessment(signals=(bad_time,)))

    def test_assumptions_do_not_count_as_verified_directional_evidence(self):
        signals = complete_signals() + (
            TeamStorylineSignal(
                "quarterback_stability_and_development",
                "A young quarterback may make a leap.",
                "positive",
                "assumption",
                observed_at="2026-08-20T12:00:00Z",
                available_at="2026-08-20T12:05:00Z",
            ),
        )
        report = build_team_storyline_report(assessment(signals=signals))
        self.assertEqual(report["verified_positive_signal_count"], 0)
        self.assertEqual(
            report["verified_signal_balance"],
            "insufficient_verified_directional_evidence",
        )

    def test_full_32_team_cohort_is_required_and_never_ranked(self):
        teams = tuple(assessment(f"TEAM-{index:02d}") for index in range(32))
        report = build_team_storyline_cohort_report(
            teams, expected_season=2026, preseason_cutoff=CUTOFF
        )
        self.assertEqual(report["cohort_status"], "ready_for_human_review")
        self.assertEqual(report["team_count"], 32)
        self.assertEqual(report["dominance_ranking_status"], "not_calibrated")

    def test_incomplete_cohort_is_not_presented_as_a_leaguewide_assessment(self):
        report = build_team_storyline_cohort_report(
            (assessment(),), expected_season=2026, preseason_cutoff=CUTOFF
        )
        self.assertEqual(report["cohort_status"], "incomplete_32_team_cohort")
        self.assertEqual(report["missing_team_count"], 31)

    def test_duplicate_team_ids_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "unique"):
            build_team_storyline_cohort_report(
                (assessment("KC"), assessment("KC")),
                expected_season=2026,
                preseason_cutoff=CUTOFF,
            )

    def test_all_teams_must_share_season_and_cutoff(self):
        other = TeamStorylineAssessment(
            team_id="BUF",
            team_name="Buffalo",
            season=2025,
            preseason_cutoff=CUTOFF,
            signals=complete_signals(),
        )
        with self.assertRaisesRegex(ValueError, "expected season"):
            build_team_storyline_cohort_report(
                (assessment("KC"), other),
                expected_season=2026,
                preseason_cutoff=CUTOFF,
            )

    def test_incomplete_storyline_assessment_blocks_integrated_decision_readiness(self):
        incomplete = assessment(signals=complete_signals()[:1])
        report = build_decision_report(Recommendation(
            player="Example Player",
            action="Start",
            rationale="Test integration",
            evidence=(),
            team_storyline_assessments=(incomplete,),
        ))
        self.assertEqual(report["decision_status"], "incomplete_evidence")
        self.assertIn(
            "team_storyline:KC:coaching_and_scheme_continuity",
            report["coverage"]["missing_categories"],
        )
        self.assertEqual(len(report["team_storyline_assessments"]), 1)


if __name__ == "__main__":
    unittest.main()
