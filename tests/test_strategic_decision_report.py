import unittest

from dna.intelligence import Evidence, Recommendation, build_decision_report
from dna.strategic_roster_decision import StrategicRosterOpportunity


def evidence():
    return (
        Evidence("player_usage", "Role evidence supplied.", "neutral", "projected"),
        Evidence("opponent_defense", "Matchup evidence supplied.", "neutral", "verified", source="test"),
        Evidence("offense_availability", "Availability evidence supplied.", "neutral", "verified", source="test"),
        Evidence("defense_availability", "Defensive availability evidence supplied.", "neutral", "verified", source="test"),
        Evidence("weather", "Weather evidence supplied.", "neutral", "projected"),
        Evidence("league_context", "League context supplied.", "neutral", "verified", source="test"),
        Evidence("waiver_wire", "Waiver pool reviewed.", "neutral", "verified", source="test"),
    )


def blocking_opportunity(**overrides):
    values = dict(
        opportunity_id="opp-1", league_id="league-1", user_team_id="my-team",
        player_id="p-1", player_name="Scarce RB", position="RB",
        availability="available", target_opponent_team_id="rival",
        target_opponent_team_name="Rival", opponent_need_score=0.9,
        opponent_acquisition_probability=0.8, player_value_to_user=0.0,
        opponent_value_if_acquired=10.0, roster_slot_cost=1.0, waiver_cost=0.0,
        alternative_opportunity_cost=1.0, opponent_need_evidence_status="verified",
        roster_capacity_verified=True, league_rules_verified=True, source="test source",
        as_of="2026-12-17T20:00:00Z", rationale="Verified positional shortage.",
    )
    values.update(overrides)
    return StrategicRosterOpportunity(**values)


class StrategicRosterIntegrationTests(unittest.TestCase):
    def test_verified_positive_blocking_option_is_embedded(self):
        rec = Recommendation(
            player="Scarce RB", action="Evaluate add", rationale="Opponent-aware move review.",
            evidence=evidence(), waiver_candidates_reviewed=True, waiver_activity_reviewed=True,
            strategic_roster_opportunities=(blocking_opportunity(),),
        )
        report = build_decision_report(rec)
        self.assertEqual(report["decision_status"], "ready_for_human_review")
        strategic = report["strategic_roster_management"][0]
        self.assertEqual(strategic["suggested_action"], "consider_claim")
        self.assertGreater(strategic["expected_opponent_denial_value"], 0)

    def test_unverified_blocking_opportunity_blocks_ready_status(self):
        rec = Recommendation(
            player="Scarce RB", action="Evaluate add", rationale="Opponent-aware move review.",
            evidence=evidence(), waiver_candidates_reviewed=True, waiver_activity_reviewed=True,
            strategic_roster_opportunities=(blocking_opportunity(opponent_need_evidence_status="assumption"),),
        )
        report = build_decision_report(rec)
        self.assertEqual(report["decision_status"], "incomplete_evidence")
        self.assertIn("strategic_roster_management:incomplete_evidence", report["coverage"]["missing_categories"])

    def test_different_leagues_cannot_be_mixed(self):
        other = blocking_opportunity(opportunity_id="opp-2", league_id="league-2")
        rec = Recommendation(
            player="Scarce RB", action="Evaluate add", rationale="League isolation.",
            evidence=evidence(), waiver_candidates_reviewed=True, waiver_activity_reviewed=True,
            strategic_roster_opportunities=(blocking_opportunity(), other),
        )
        with self.assertRaises(ValueError):
            build_decision_report(rec)


if __name__ == "__main__":
    unittest.main()
