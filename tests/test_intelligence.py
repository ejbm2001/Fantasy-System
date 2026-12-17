import unittest

from dna.coaching_change import CoachingChangeAssessment, CoachingSignal, REQUIRED_SIGNAL_CATEGORIES
from dna.opponent_transaction_intelligence import LeagueTransaction, TeamTransactionLeg, TransactionPlayer, PlayerAvailability
from dna.intelligence import (
    Alternative,
    Evidence,
    Recommendation,
    build_decision_report,
)


def complete_evidence():
    return (
        Evidence("player_usage", "Projected routes and snaps are stable.", "advantage", "projected", confidence=0.78),
        Evidence("opponent_defense", "Opponent has allowed above-average production to this position.", "advantage", "verified", source="Opponent matchup feed", observed_at="2026-12-06T12:00:00Z"),
        Evidence("offense_availability", "Starting quarterback is listed as active.", "advantage", "verified", source="Official inactive report", observed_at="2026-12-06T17:00:00Z"),
        Evidence("defense_availability", "Opponent starting cornerback status is not confirmed.", "neutral", "unknown"),
        Evidence("weather", "Outdoor kickoff; forecast currently indicates light wind.", "neutral", "projected", source="Stadium forecast", observed_at="2026-12-06T12:00:00Z"),
        Evidence("league_context", "Team is in a must-win position for playoff qualification.", "advantage", "verified", source="League standings", observed_at="2026-12-06T12:00:00Z"),
        Evidence("waiver_wire", "Two available alternatives were compared.", "neutral", "verified", source="League roster and waiver feed", observed_at="2026-12-06T12:00:00Z"),
    )


class DecisionReportTests(unittest.TestCase):
    def test_complete_report_explains_pros_cons_and_unknowns(self):
        rec = Recommendation(
            player="Example Player",
            action="Start",
            rationale="Expected role and matchup create the strongest supported option.",
            evidence=complete_evidence(),
            alternatives=(Alternative("Bench option", "Lower projected workload."),),
            league_position="Must win to remain in playoff contention",
            waiver_candidates_reviewed=True,
            waiver_activity_reviewed=True,
        )
        report = build_decision_report(rec)
        self.assertEqual(report["decision_status"], "ready_for_human_review")
        self.assertTrue(report["advantages"])
        self.assertTrue(report["explicit_unknowns"])
        self.assertTrue(report["disadvantages_and_risks"] == [])
        self.assertEqual(report["alternatives"][0]["label"], "Bench option")

    def test_missing_categories_blocks_ready_status(self):
        rec = Recommendation(
            player="Example Player",
            action="Add",
            rationale="Potential workload increase.",
            evidence=(Evidence("player_usage", "Role may increase.", "advantage", "assumption"),),
        )
        report = build_decision_report(rec)
        self.assertEqual(report["decision_status"], "incomplete_evidence")
        self.assertIn("opponent_defense", report["coverage"]["missing_categories"])
        self.assertIn("weather", report["coverage"]["missing_categories"])

    def test_indoor_or_irrelevant_weather_does_not_require_weather(self):
        rec = Recommendation(
            player="Example Player",
            action="Hold",
            rationale="No superior alternative identified.",
            evidence=tuple(x for x in complete_evidence() if x.category != "weather"),
            weather_relevant=False,
            waiver_candidates_reviewed=True,
            waiver_activity_reviewed=True,
        )
        report = build_decision_report(rec)
        self.assertNotIn("weather", report["coverage"]["required_categories"])

    def test_verified_evidence_requires_source(self):
        rec = Recommendation(
            player="Example Player",
            action="Start",
            rationale="Test",
            evidence=(Evidence("player_usage", "Usage is high.", "advantage", "verified"),),
        )
        with self.assertRaises(ValueError):
            build_decision_report(rec)

    def test_confidence_must_be_in_range(self):
        rec = Recommendation(
            player="Example Player",
            action="Start",
            rationale="Test",
            evidence=(Evidence("player_usage", "Usage is high.", "advantage", "projected", confidence=1.2),),
        )
        with self.assertRaises(ValueError):
            build_decision_report(rec)

    def test_waiver_review_is_mandatory(self):
        rec = Recommendation(
            player="Example Player",
            action="Add",
            rationale="Role is trending up.",
            evidence=complete_evidence(),
            waiver_candidates_reviewed=True,
            waiver_activity_reviewed=False,
        )
        report = build_decision_report(rec)
        self.assertEqual(report["decision_status"], "incomplete_evidence")
        self.assertIn("waiver_activity_reviewed", report["coverage"]["missing_categories"])

    def test_coaching_change_assessment_is_included_and_gates_incomplete_evidence(self):
        signals = tuple(CoachingSignal(category=category, finding=f'Observed {category}.', impact='neutral', status='verified', source='Test source', observed_at='2026-12-17T12:00:00Z') for category in REQUIRED_SIGNAL_CATEGORIES)
        assessment = CoachingChangeAssessment(team='Example Team', event='Offensive coordinator replaced', event_at='2026-12-10T12:00:00Z', signals=signals, sample_size=3, comparison_window='Three games before and after')
        rec = Recommendation(player='Example Player', action='Start', rationale='Role and matchup support the decision.', evidence=complete_evidence(), waiver_candidates_reviewed=True, waiver_activity_reviewed=True, coaching_change=assessment)
        report = build_decision_report(rec)
        self.assertEqual(report['decision_status'], 'ready_for_human_review')
        self.assertEqual(report['coaching_change_assessment']['assessment_status'], 'ready_for_human_review')

    def test_incomplete_coaching_change_evidence_blocks_overall_readiness(self):
        assessment = CoachingChangeAssessment(team='Example Team', event='Head coach dismissed', event_at='2026-12-10T12:00:00Z', signals=())
        rec = Recommendation(player='Example Player', action='Start', rationale='Test', evidence=complete_evidence(), waiver_candidates_reviewed=True, waiver_activity_reviewed=True, coaching_change=assessment)
        report = build_decision_report(rec)
        self.assertEqual(report['decision_status'], 'incomplete_evidence')
        self.assertIn('coaching_change:leadership_change', report['coverage']['missing_categories'])

    def test_disadvantages_are_separated_from_advantages(self):
        evidence = complete_evidence() + (
            Evidence("game_script", "Team may trail and lose rushing volume.", "disadvantage", "projected", confidence=0.61),
        )
        rec = Recommendation(
            player="Example Player",
            action="Start",
            rationale="Projected opportunity outweighs risk.",
            evidence=evidence,
            waiver_candidates_reviewed=True,
            waiver_activity_reviewed=True,
        )
        report = build_decision_report(rec)
        self.assertEqual(len(report["disadvantages_and_risks"]), 1)
        self.assertEqual(report["disadvantages_and_risks"][0]["category"], "game_script")


    def test_opponent_transaction_assessment_is_embedded(self):
        transaction = LeagueTransaction(
            "tx-1", "league-1", "drop", "verified",
            "2026-12-17T18:00:00Z", "2026-12-17T18:05:00Z", "Yahoo",
            (TeamTransactionLeg("opponent", "Opponent", (), (TransactionPlayer("p1", "Released RB", "RB"),)),),
        )
        availability = PlayerAvailability("p1", "league-1", "available", "2026-12-17T19:00:00Z")
        rec = Recommendation(
            player="Example Player", action="Hold", rationale="Test",
            evidence=complete_evidence(), waiver_candidates_reviewed=True, waiver_activity_reviewed=True,
            opponent_transactions=(transaction,), opponent_player_availability=(availability,),
            opponent_transaction_league_id="league-1", opponent_transaction_user_team_id="user",
            opponent_transactions_as_of="2026-12-17T20:00:00Z", opponent_transaction_history_complete=True,
        )
        report = build_decision_report(rec)
        self.assertEqual(report["decision_status"], "ready_for_human_review")
        self.assertEqual(report["opponent_transaction_intelligence"]["dropped_player_opportunities"][0]["player_name"], "Released RB")

    def test_incomplete_opponent_transaction_evidence_blocks_decision_readiness(self):
        transaction = LeagueTransaction(
            "tx-1", "league-1", "add", "unknown",
            "2026-12-17T18:00:00Z", "2026-12-17T18:05:00Z", "Provider",
            (TeamTransactionLeg("opponent", "Opponent", (TransactionPlayer("p1", "Added RB", "RB"),), ()),),
        )
        rec = Recommendation(
            player="Example Player", action="Hold", rationale="Test",
            evidence=complete_evidence(), waiver_candidates_reviewed=True, waiver_activity_reviewed=True,
            opponent_transactions=(transaction,), opponent_transaction_league_id="league-1",
            opponent_transaction_user_team_id="user", opponent_transactions_as_of="2026-12-17T20:00:00Z",
        )
        report = build_decision_report(rec)
        self.assertEqual(report["decision_status"], "incomplete_evidence")
        self.assertIn("opponent_transactions:incomplete_evidence", report["coverage"]["missing_categories"])


if __name__ == "__main__":
    unittest.main()
