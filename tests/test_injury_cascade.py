import unittest

from dna.intelligence import Recommendation, build_decision_report
from dna.injury_cascade import build_injury_domino_report
from dna.player_team_cascade import CascadeAssessment, CascadeLink, CascadeNode


AS_OF = "2026-12-17T20:00:00Z"


def injury():
    return {
        "event_id": "inj-1", "event_type": "injury_status",
        "entity_type": "player", "entity_id": "starter",
        "entity_name": "Starting RB", "team_id": "T1",
        "team_name": "Example", "status": "out",
        "event_at": "2026-12-17T15:00:00Z",
        "retrieved_at": "2026-12-17T15:05:00Z",
        "observed_at": "2026-12-17T15:04:00Z",
        "related_entity_id": None, "details": {"position": "RB"},
    }


def promotion():
    return {
        "event_id": "depth-1", "event_type": "depth_chart_change",
        "entity_type": "player", "entity_id": "backup",
        "entity_name": "Backup RB", "team_id": "T1",
        "team_name": "Example", "status": "promoted",
        "event_at": "2026-12-17T15:10:00Z",
        "retrieved_at": "2026-12-17T15:15:00Z",
        "observed_at": "2026-12-17T15:14:00Z",
        "related_entity_id": "starter", "details": {"position": "RB"},
    }


def cascade(root="starter", include_backup=True):
    nodes = [
        CascadeNode("starter", "Starting RB", "player", "Example"),
        CascadeNode("backup", "Backup RB", "player", "Example"),
        CascadeNode("qb", "Quarterback", "player", "Example"),
        CascadeNode("wr", "Wide Receiver", "player", "Example"),
        CascadeNode("opponent_def", "Opponent Defense", "defense", "Opponent"),
    ]
    links = [
        CascadeLink("starter", "backup", "Vacated role may create replacement opportunity",
                    "positive", "projected", "direct", confidence=0.7),
        CascadeLink("backup", "qb", "Pass protection role may affect quarterback dropbacks",
                    "unknown", "unknown", "downstream"),
        CascadeLink("qb", "wr", "Checkdown distribution may change receiver targets",
                    "unknown", "assumption", "downstream"),
    ]
    if not include_backup:
        links = links[1:]
    return CascadeAssessment(
        root_entity_id=root,
        event="Starting running back ruled out",
        event_at="2026-12-17T15:00:00Z",
        nodes=tuple(nodes),
        links=tuple(links),
    )


class InjuryCascadeTests(unittest.TestCase):
    def test_joins_confirmed_injury_replacement_and_downstream_effects(self):
        report = build_injury_domino_report(
            [injury(), promotion()], [], (cascade(),), as_of=AS_OF
        )
        self.assertEqual(report["assessment_status"], "ready_for_human_review")
        self.assertEqual(report["coverage"]["joined_chain_count"], 1)
        chain = report["joined_injury_domino_chains"][0]
        self.assertEqual(chain["replacement_candidate"]["candidate_player_id"], "backup")
        self.assertEqual(len(chain["downstream_entities"]), 3)
        self.assertEqual(len(chain["explicit_unknowns"]), 2)
        self.assertEqual(len(chain["assumptions_and_projections"]), 2)

    def test_wrong_cascade_root_does_not_join(self):
        report = build_injury_domino_report(
            [injury(), promotion()], [], (cascade(root="other-player"),), as_of=AS_OF
        )
        self.assertEqual(report["assessment_status"], "incomplete_evidence")
        self.assertEqual(report["joined_injury_domino_chains"], [])
        self.assertEqual(len(report["unmatched_cascade_roots"]), 1)

    def test_replacement_must_be_reachable_from_injury_root(self):
        report = build_injury_domino_report(
            [injury(), promotion()], [], (cascade(include_backup=False),), as_of=AS_OF
        )
        self.assertEqual(report["assessment_status"], "incomplete_evidence")
        self.assertEqual(report["coverage"]["replacement_candidates_without_cascade"], 1)

    def test_every_replacement_candidate_needs_its_own_cascade_coverage(self):
        second = promotion()
        second.update({
            "event_id": "depth-2", "entity_id": "third-string",
            "entity_name": "Third-string RB",
        })
        report = build_injury_domino_report(
            [injury(), promotion(), second], [], (cascade(),), as_of=AS_OF
        )
        self.assertEqual(report["assessment_status"], "incomplete_evidence")
        self.assertEqual(report["coverage"]["replacement_candidates_without_cascade"], 1)
        self.assertEqual(
            report["replacement_candidates_without_cascade"][0]["candidate_player_id"],
            "third-string",
        )

    def test_questionable_injury_cannot_be_used_as_cascade_root(self):
        row = injury()
        row["status"] = "questionable"
        report = build_injury_domino_report(
            [row, promotion()], [], (cascade(),), as_of=AS_OF
        )
        self.assertEqual(report["assessment_status"], "incomplete_evidence")
        self.assertEqual(report["joined_injury_domino_chains"], [])

    def test_future_cascade_root_is_not_eligible(self):
        row = injury()
        row["retrieved_at"] = "2026-12-17T21:00:00Z"
        report = build_injury_domino_report(
            [row, promotion()], [], (cascade(),), as_of=AS_OF
        )
        self.assertEqual(report["assessment_status"], "incomplete_evidence")

    def test_decision_report_includes_and_gates_injury_domino_assessment(self):
        report = build_injury_domino_report(
            [injury()], [], (), as_of=AS_OF
        )
        decision = build_decision_report(Recommendation(
            player="Backup RB", action="Evaluate waiver add",
            rationale="Review the injury domino evidence.", evidence=(),
            injury_domino_assessment=report,
        ))
        self.assertEqual(decision["injury_domino_assessment"]["assessment_status"],
                         "incomplete_evidence")
        self.assertIn("injury_domino:incomplete_evidence",
                      decision["coverage"]["missing_categories"])

    def test_injury_without_source_observation_time_is_not_a_root(self):
        row = injury()
        row.pop("observed_at")
        report = build_injury_domino_report([row, promotion()], [], (cascade(),), as_of=AS_OF)
        self.assertEqual(report["assessment_status"], "incomplete_evidence")
        self.assertEqual(report["joined_injury_domino_chains"], [])

    def test_future_source_observation_time_is_not_a_root(self):
        row = injury()
        row["observed_at"] = "2026-12-17T20:01:00Z"
        report = build_injury_domino_report([row, promotion()], [], (cascade(),), as_of=AS_OF)
        self.assertEqual(report["assessment_status"], "incomplete_evidence")

    def test_timezone_is_required(self):
        with self.assertRaises(ValueError):
            build_injury_domino_report(
                [injury(), promotion()], [], (cascade(),),
                as_of="2026-12-17T20:00:00",
            )


if __name__ == "__main__":
    unittest.main()
