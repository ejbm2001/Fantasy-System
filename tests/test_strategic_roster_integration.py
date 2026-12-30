import unittest
from dna.intelligence import Evidence, Recommendation, build_decision_report
from dna.strategic_roster_management import StrategicRosterOpportunity

def base_evidence():
    categories = ("player_usage", "opponent_defense", "offense_availability",
                  "defense_availability", "league_context", "waiver_wire", "weather")
    return tuple(Evidence(category, "Verified test evidence", "neutral", "verified",
                          "test source", "2026-12-17T18:00:00Z", 0.9)
                 for category in categories)

def candidate(**changes):
    values = dict(
        league_id="league-a", user_team_id="mine", opponent_team_id="rival",
        player_id="p1", player_name="Blocking RB", position="RB",
        availability="available", opponent_need_status="verified",
        opponent_need_confidence=0.95, opponent_acquisition_probability=0.9,
        user_roster_value=1.0, opponent_denial_value=10.0,
        roster_slot_cost=1.0, drop_cost=1.0, waiver_cost=1.0,
        alternative_opportunity_cost=1.0, roster_space_available=True,
        league_rules_verified=True, as_of="2026-12-17T19:00:00Z",
        source="league roster snapshot")
    values.update(changes)
    return StrategicRosterOpportunity(**values)

class StrategicRosterIntegrationTests(unittest.TestCase):
    def test_strategic_blocking_assessment_is_embedded_in_decision_report(self):
        recommendation = Recommendation(
            player="Example", action="Hold", rationale="test",
            evidence=base_evidence(), waiver_candidates_reviewed=True,
            waiver_activity_reviewed=True,
            strategic_roster_opportunities=(candidate(),))
        report = build_decision_report(recommendation)
        self.assertEqual(report["strategic_roster_management"][0]["decision"], "claim_to_block")
        self.assertEqual(report["decision_status"], "ready_for_human_review")

    def test_opportunities_from_multiple_leagues_cannot_be_mixed(self):
        first = candidate()
        second = candidate(league_id="league-b")
        recommendation = Recommendation(
            player="Example", action="Hold", rationale="test",
            evidence=base_evidence(), waiver_candidates_reviewed=True,
            waiver_activity_reviewed=True,
            strategic_roster_opportunities=(first, second))
        with self.assertRaises(ValueError):
            build_decision_report(recommendation)

if __name__ == "__main__":
    unittest.main()
