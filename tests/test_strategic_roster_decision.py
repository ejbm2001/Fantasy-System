import unittest

from dna.strategic_roster_decision import (
    StrategicRosterOpportunity, assess_strategic_roster_opportunity,
)

AS_OF = "2026-12-17T20:00:00Z"


def opportunity(**overrides):
    values = dict(
        opportunity_id="opp-1", league_id="league-1", user_team_id="my-team",
        player_id="player-1", player_name="Scarce RB", position="RB",
        availability="available", target_opponent_team_id="rival",
        target_opponent_team_name="Playoff Rival", opponent_need_score=0.9,
        opponent_acquisition_probability=0.85, player_value_to_user=0.0,
        opponent_value_if_acquired=10.0, roster_slot_cost=1.0, waiver_cost=0.0,
        alternative_opportunity_cost=1.0, opponent_need_evidence_status="verified",
        roster_capacity_verified=True, league_rules_verified=True,
        source="verified league roster and waiver snapshot", as_of=AS_OF,
        rationale="Rival has a documented shortage at a scarce position.",
    )
    values.update(overrides)
    return StrategicRosterOpportunity(**values)


class StrategicRosterDecisionTests(unittest.TestCase):
    def test_positive_blocking_only_move_requires_verified_need_and_beats_cost(self):
        report = assess_strategic_roster_opportunity(opportunity())
        self.assertTrue(report["blocking_only_move"])
        self.assertGreater(report["net_decision_value"], 0)
        self.assertEqual(report["suggested_action"], "consider_claim")

    def test_speculative_opponent_intent_cannot_trigger_blocking_only_claim(self):
        report = assess_strategic_roster_opportunity(
            opportunity(opponent_need_evidence_status="assumption")
        )
        self.assertEqual(report["suggested_action"], "do_not_claim_until_gaps_resolved")
        self.assertIn("blocking_only_move_lacks_strong_verified_opponent_need", report["gaps"])

    def test_unknown_availability_blocks_recommendation(self):
        report = assess_strategic_roster_opportunity(opportunity(availability="unknown"))
        self.assertEqual(report["suggested_action"], "do_not_claim_until_gaps_resolved")

    def test_roster_and_rules_must_be_verified(self):
        report = assess_strategic_roster_opportunity(
            opportunity(roster_capacity_verified=False, league_rules_verified=False)
        )
        self.assertIn("roster_capacity_not_verified", report["gaps"])
        self.assertIn("league_acquisition_rules_not_verified", report["gaps"])

    def test_direct_roster_value_can_justify_add_without_blocking_claim(self):
        report = assess_strategic_roster_opportunity(
            opportunity(
                player_value_to_user=5.0, opponent_need_evidence_status="unknown",
                opponent_need_score=0.0, opponent_acquisition_probability=0.0,
            )
        )
        self.assertFalse(report["blocking_only_move"])
        self.assertEqual(report["suggested_action"], "consider_claim")

    def test_negative_net_value_recommends_hold(self):
        report = assess_strategic_roster_opportunity(
            opportunity(roster_slot_cost=6.0, alternative_opportunity_cost=5.0)
        )
        self.assertEqual(report["suggested_action"], "hold_or_choose_alternative")

    def test_cross_team_and_invalid_probability_are_rejected(self):
        with self.assertRaises(ValueError):
            assess_strategic_roster_opportunity(opportunity(target_opponent_team_id="my-team"))
        with self.assertRaises(ValueError):
            assess_strategic_roster_opportunity(opportunity(opponent_need_score=1.2))


if __name__ == "__main__":
    unittest.main()
