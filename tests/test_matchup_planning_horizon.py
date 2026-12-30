import unittest

from dna.intelligence import Evidence, Recommendation, build_decision_report


def evidence():
    return (
        Evidence("player_usage", "Usage.", "neutral", "projected"),
        Evidence("opponent_defense", "Defense.", "neutral", "verified", source="test"),
        Evidence("offense_availability", "Offense status.", "neutral", "verified", source="test"),
        Evidence("defense_availability", "Defense status.", "neutral", "verified", source="test"),
        Evidence("weather", "Weather.", "neutral", "projected"),
        Evidence("league_context", "Standings.", "neutral", "verified", source="test"),
        Evidence("waiver_wire", "Pool.", "neutral", "verified", source="test"),
    )


def plan(matchup_id, **overrides):
    data = {
        "matchup_id": matchup_id,
        "as_of": "2026-12-17T20:00:00Z",
        "rationale": "Opponent positional matchup and schedule context.",
        "evidence": [{"source": "league schedule", "status": "verified"}],
        "actions_to_prepare": ["monitor injury reports", "compare waiver options"],
    }
    data.update(overrides)
    return data


class MatchupPlanningHorizonTests(unittest.TestCase):
    def test_current_and_upcoming_matchups_are_both_included(self):
        rec = Recommendation(
            player="Player", action="Hold", rationale="Preserve roster flexibility.",
            evidence=evidence(), waiver_candidates_reviewed=True, waiver_activity_reviewed=True,
            current_matchup_plan=plan("week-16"),
            upcoming_matchup_plans=(plan("week-17"), plan("week-18")),
        )
        report = build_decision_report(rec)
        horizon = report["matchup_planning_horizon"]
        self.assertEqual(horizon["current"]["matchup_id"], "week-16")
        self.assertEqual([x["matchup_id"] for x in horizon["upcoming"]], ["week-17", "week-18"])
        self.assertTrue(horizon["planning_horizon_required"])

    def test_matchup_without_evidence_blocks_ready_status(self):
        rec = Recommendation(
            player="Player", action="Hold", rationale="Planning.",
            evidence=evidence(), waiver_candidates_reviewed=True, waiver_activity_reviewed=True,
            current_matchup_plan=plan("week-16", evidence=[]),
        )
        report = build_decision_report(rec)
        self.assertEqual(report["decision_status"], "incomplete_evidence")
        self.assertIn("matchup_plan:week-16:evidence", report["coverage"]["missing_categories"])

    def test_matchup_requires_timezone_aware_as_of(self):
        rec = Recommendation(
            player="Player", action="Hold", rationale="Planning.",
            evidence=evidence(), waiver_candidates_reviewed=True, waiver_activity_reviewed=True,
            current_matchup_plan=plan("week-16", as_of="2026-12-17T20:00:00"),
        )
        with self.assertRaises(ValueError):
            build_decision_report(rec)


if __name__ == "__main__":
    unittest.main()
