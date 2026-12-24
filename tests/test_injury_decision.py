import unittest
from datetime import datetime, timedelta, timezone

from dna.injury_decision import (
    InjuryDecisionInput, WorkloadReadiness, assess_injury_decision,
)
from dna.competitive_urgency import CompetitiveContext
from dna.models import EvidenceRecord, EvidenceStatus
from dna.team_standings_feed import NFLTeamStanding

NOW = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)


def ev(eid, source, *, status=EvidenceStatus.INFERRED, at=NOW):
    return EvidenceRecord(eid, status, source, at, f"Evidence about Amon-Ra St. Brown DET: {source}")


def standing(team="DET", *, at=NOW, clinched=False):
    return NFLTeamStanding(
        team_id="1", team=team, team_name="Detroit Lions", conference="NFC",
        division="North", wins=11, losses=4, ties=0, win_pct=.733,
        points_for=400, points_against=350, playoff_seed=5, games_behind=0,
        streak="W1", clinched=clinched, eliminated=False, retrieved_at=at,
        evidence=ev("standings", "espn-standings", at=at),
    )


class InjuryDecisionIntegrationTests(unittest.TestCase):
    def make_input(self, **overrides):
        values = dict(
            player_name="Amon-Ra St. Brown", team="DET",
            injury_evidence=(ev("injury", "nflverse-injury-reports"),),
            coaching_evidence=(ev("coach", "coach-presser"),),
            baseline_play_probability=.50, medical_clearance=True,
            injury_severity=.4, practice_readiness=.7, contact_tolerance=.5,
            workload=WorkloadReadiness(.65, "beat-reporter estimate"),
            competitive_context=CompetitiveContext(
                must_win=True, division_swing=True, seeding_swing=True,
                elimination_risk=False, next_opponent_importance=.8,
            ),
        )
        values.update(overrides)
        return InjuryDecisionInput(**values)

    def test_full_fresh_evidence_connects_all_inputs(self):
        result = assess_injury_decision(self.make_input(), standing(), now=NOW)
        self.assertEqual(result.evidence_gate, "pass")
        self.assertIsNotNone(result.availability.estimated_play_probability)
        self.assertEqual(result.workload_label, "managed")
        self.assertEqual(result.injury_evidence_status, EvidenceStatus.INFERRED)
        self.assertEqual(result.coaching_evidence_status, EvidenceStatus.INFERRED)
        self.assertIn("injury", result.source_evidence_ids)
        self.assertIn("coach", result.source_evidence_ids)
        self.assertIn("standings", result.source_evidence_ids)

    def test_unknown_medical_clearance_withholds_probability(self):
        result = assess_injury_decision(
            self.make_input(medical_clearance=None), standing(), now=NOW
        )
        self.assertIsNone(result.availability.estimated_play_probability)
        self.assertEqual(result.availability.medical_gate, "unknown")

    def test_stale_coach_comment_holds_integrated_probability(self):
        stale = ev("old-coach", "coach-presser", at=NOW - timedelta(days=3))
        result = assess_injury_decision(
            self.make_input(coaching_evidence=(stale,)), standing(), now=NOW
        )
        self.assertEqual(result.evidence_gate, "hold")
        self.assertIsNone(result.availability.estimated_play_probability)
        self.assertTrue(any("coaching evidence" in reason for reason in result.reasons))

    def test_wrong_team_standings_hold(self):
        result = assess_injury_decision(self.make_input(), standing("CHI"), now=NOW)
        self.assertEqual(result.evidence_gate, "hold")
        self.assertIsNone(result.availability.estimated_play_probability)

    def test_stale_standings_hold(self):
        old = standing(at=NOW - timedelta(days=2))
        result = assess_injury_decision(self.make_input(), old, now=NOW)
        self.assertEqual(result.evidence_gate, "hold")
        self.assertIsNone(result.availability.estimated_play_probability)

    def test_workload_is_independent_of_active_probability(self):
        result = assess_injury_decision(
            self.make_input(workload=WorkloadReadiness(None)), standing(), now=NOW
        )
        self.assertIsNotNone(result.availability.estimated_play_probability)
        self.assertEqual(result.workload_label, "unknown")
        self.assertIsNone(result.workload_fraction)

    def test_explicit_not_cleared_cannot_be_overridden_by_must_win(self):
        result = assess_injury_decision(
            self.make_input(medical_clearance=False), standing(), now=NOW
        )
        self.assertIsNone(result.availability.estimated_play_probability)
        self.assertEqual(result.availability.medical_gate, "not_cleared")


    def test_conflicting_coach_evidence_holds_probability(self):
        coach = ev("coach-conflict", "coach-presser")
        result = assess_injury_decision(
            self.make_input(
                coaching_evidence=(coach,),
                conflicted_evidence_ids=("coach-conflict",),
            ),
            standing(), now=NOW,
        )
        self.assertEqual(result.evidence_gate, "hold")
        self.assertIsNone(result.availability.estimated_play_probability)

    def test_wrong_player_injury_evidence_holds_probability(self):
        wrong = EvidenceRecord(
            "wrong-player", EvidenceStatus.VERIFIED, "nflverse",
            NOW, "Jahmyr Gibbs DET practice limited",
        )
        result = assess_injury_decision(
            self.make_input(injury_evidence=(wrong,)), standing(), now=NOW
        )
        self.assertEqual(result.evidence_gate, "hold")
        self.assertIsNone(result.availability.estimated_play_probability)
        self.assertTrue(any("identity" in reason for reason in result.reasons))

    def test_invalid_workload_fraction_rejected(self):
        with self.assertRaises(ValueError):
            assess_injury_decision(
                self.make_input(workload=WorkloadReadiness(1.2)), standing(), now=NOW
            )


if __name__ == "__main__":
    unittest.main()
