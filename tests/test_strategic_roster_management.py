import unittest
from dna.strategic_roster_management import StrategicRosterOpportunity, assess_strategic_roster_opportunity

def opportunity(**changes):
    values = dict(
        league_id="league-a", user_team_id="mine", opponent_team_id="rival",
        player_id="p1", player_name="Available RB", position="RB",
        availability="available", opponent_need_status="verified",
        opponent_need_confidence=0.95, opponent_acquisition_probability=0.9,
        user_roster_value=1.0, opponent_denial_value=10.0,
        roster_slot_cost=1.0, drop_cost=1.0, waiver_cost=1.0,
        alternative_opportunity_cost=1.0, roster_space_available=True,
        league_rules_verified=True, as_of="2026-12-17T19:00:00Z",
        source="league roster and transaction snapshot",
    )
    values.update(changes)
    return StrategicRosterOpportunity(**values)

class StrategicRosterManagementTests(unittest.TestCase):
    def test_verified_high_value_block_can_be_recommended(self):
        result = assess_strategic_roster_opportunity(opportunity())
        self.assertEqual(result["decision"], "claim_to_block")
        self.assertGreater(result["net_value_including_denial"], 0)

    def test_positive_own_value_claim_does_not_need_blocking_credit(self):
        result = assess_strategic_roster_opportunity(opportunity(user_roster_value=8.0))
        self.assertEqual(result["decision"], "claim_for_own_value")

    def test_speculative_opponent_need_only_triggers_monitoring(self):
        result = assess_strategic_roster_opportunity(opportunity(opponent_need_status="assumption"))
        self.assertEqual(result["decision"], "monitor")

    def test_unknown_availability_never_recommends_claim(self):
        result = assess_strategic_roster_opportunity(opportunity(availability="unknown"))
        self.assertEqual(result["decision"], "monitor")

    def test_no_roster_space_blocks_claim(self):
        result = assess_strategic_roster_opportunity(opportunity(roster_space_available=False))
        self.assertEqual(result["decision"], "hold_or_no_move")

    def test_unverified_league_rules_block_claim(self):
        result = assess_strategic_roster_opportunity(opportunity(league_rules_verified=False))
        self.assertEqual(result["decision"], "hold_or_no_move")

    def test_blocking_not_recommended_when_cost_exceeds_benefit(self):
        result = assess_strategic_roster_opportunity(opportunity(
            opponent_denial_value=2.0, opponent_acquisition_probability=0.5,
            opponent_need_confidence=0.5))
        self.assertEqual(result["decision"], "hold_or_no_move")

    def test_team_cannot_be_its_own_opponent(self):
        with self.assertRaises(ValueError):
            assess_strategic_roster_opportunity(opportunity(opponent_team_id="mine"))

    def test_negative_costs_are_rejected(self):
        with self.assertRaises(ValueError):
            assess_strategic_roster_opportunity(opportunity(waiver_cost=-1))

    def test_probabilities_are_bounded(self):
        with self.assertRaises(ValueError):
            assess_strategic_roster_opportunity(opportunity(opponent_acquisition_probability=1.5))

if __name__ == "__main__":
    unittest.main()
