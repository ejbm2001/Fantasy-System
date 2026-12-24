import unittest
from datetime import datetime, timezone

from dna.injury_lineup_gate import LineupProposal, gate_lineup_proposal
from dna.injury_decision import (
    InjuryDecisionAssessment, InjuryDecisionInput, WorkloadReadiness, assess_injury_decision,
)
from dna.competitive_urgency import CompetitiveContext
from dna.models import EvidenceRecord, EvidenceStatus
from dna.team_standings_feed import NFLTeamStanding

NOW = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)


def ev(eid, source):
    return EvidenceRecord(eid, EvidenceStatus.VERIFIED, source, NOW,
                          f"Amon-Ra St. Brown DET {source}")


def make_assessment(**overrides):
    values = dict(
        player_name="Amon-Ra St. Brown", team="DET",
        injury_evidence=(ev("injury", "injury report"),),
        coaching_evidence=(ev("coach", "coach update"),),
        baseline_play_probability=.7, medical_clearance=True,
        workload=WorkloadReadiness(.65, "independent workload estimate"),
        competitive_context=CompetitiveContext(must_win=True),
    )
    values.update(overrides)
    item = InjuryDecisionInput(**values)
    standing = NFLTeamStanding(
        team_id="1", team="DET", team_name="Detroit Lions", conference="NFC",
        division="North", wins=10, losses=5, ties=0, win_pct=.667,
        points_for=400, points_against=350, playoff_seed=5, games_behind=0,
        streak="W1", clinched=False, eliminated=False, retrieved_at=NOW,
        evidence=ev("standing", "standings"),
    )
    return assess_injury_decision(item, standing, now=NOW)


class InjuryLineupGateTests(unittest.TestCase):
    def proposal(self, **kwargs):
        values = dict(player_name="Amon-Ra St. Brown", team="DET",
                      proposed_action="start", proposal_id="p-1")
        values.update(kwargs)
        return LineupProposal(**values)

    def test_fresh_cleared_known_workload_can_reach_ranker(self):
        result = gate_lineup_proposal(self.proposal(), make_assessment())
        self.assertEqual(result.status, "eligible_for_downstream_ranking")
        self.assertEqual(result.proposed_action, "start")
        self.assertIsNotNone(result.estimated_play_probability)
        self.assertEqual(result.workload_fraction, .65)

    def test_unknown_clearance_holds(self):
        result = gate_lineup_proposal(
            self.proposal(), make_assessment(medical_clearance=None)
        )
        self.assertEqual(result.status, "hold_for_review")
        self.assertIsNone(result.proposed_action)
        self.assertIsNone(result.estimated_play_probability)

    def test_unknown_workload_holds(self):
        result = gate_lineup_proposal(
            self.proposal(), make_assessment(workload=WorkloadReadiness())
        )
        self.assertEqual(result.status, "hold_for_review")
        self.assertIn("expected workload is unknown", result.reasons)

    def test_player_or_team_mismatch_holds(self):
        assessment = make_assessment()
        result = gate_lineup_proposal(
            self.proposal(player_name="Different Player", team="CHI"), assessment
        )
        self.assertEqual(result.status, "hold_for_review")
        self.assertIsNone(result.proposed_action)
        self.assertEqual(len(result.reasons), 2)

    def test_non_clearance_holds_even_with_must_win(self):
        result = gate_lineup_proposal(
            self.proposal(), make_assessment(medical_clearance=False)
        )
        self.assertEqual(result.status, "hold_for_review")
        self.assertIsNone(result.proposed_action)


if __name__ == "__main__":
    unittest.main()
