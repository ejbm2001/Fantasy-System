import unittest

from dna.player_team_cascade import (
    CascadeAssessment,
    CascadeLink,
    CascadeNode,
    build_cascade_report,
)
from dna.intelligence import Recommendation, build_decision_report


def sample_assessment():
    nodes = (
        CascadeNode("qb", "Starting QB", "player", "Example"),
        CascadeNode("ol", "Offensive line", "position_group", "Example"),
        CascadeNode("rb", "Starting RB", "player", "Example", "Rushing workload"),
        CascadeNode("wr", "Starting WR", "player", "Example", "Route and target opportunity"),
        CascadeNode("opp_def", "Opponent defense", "defense", "Opponent"),
        CascadeNode("opp_qb", "Opponent QB", "player", "Opponent"),
        CascadeNode("k", "Kicker", "player", "Example"),
    )
    links = (
        CascadeLink("ol", "qb", "Protection breakdown raises pressure risk", "negative", "projected", "direct", confidence=0.7),
        CascadeLink("ol", "rb", "Run blocking efficiency may decline", "negative", "projected", "direct", confidence=0.65),
        CascadeLink("qb", "wr", "Pressure may shorten routes and reduce downfield opportunity", "negative", "assumption", "downstream"),
        CascadeLink("opp_def", "opp_qb", "More defensive snaps may create additional opponent possessions", "positive", "assumption", "downstream"),
        CascadeLink("qb", "k", "Drive efficiency may affect field-goal opportunities", "unknown", "unknown"),
    )
    return CascadeAssessment(
        root_entity_id="ol",
        event="Starting left tackle unavailable",
        event_at="2026-12-17T12:00:00Z",
        nodes=nodes,
        links=links,
        scenario="Offensive line availability scenario",
    )


class PlayerTeamCascadeTests(unittest.TestCase):
    def test_cascade_traces_direct_and_downstream_entities(self):
        report = build_cascade_report(sample_assessment())
        self.assertEqual(report["assessment_status"], "ready_for_human_review")
        self.assertEqual(report["coverage"]["reachable_entity_count"], 4)
        self.assertEqual(report["coverage"]["direct_link_count"], 3)
        self.assertEqual(report["coverage"]["downstream_link_count"], 1)

    def test_unknown_effects_remain_explicit(self):
        report = build_cascade_report(sample_assessment())
        self.assertEqual(len(report["explicit_unknowns"]), 1)

    def test_unreachable_nodes_are_not_presented_as_impacts(self):
        report = build_cascade_report(sample_assessment())
        names = [node["name"] for node in report["impacted_entities"]]
        self.assertNotIn("Opponent QB", names)
        self.assertIn("Opponent QB", [node["name"] for node in report["coverage"]["unreachable_nodes"]])

    def test_cycles_are_rejected(self):
        assessment = CascadeAssessment(
            root_entity_id="a", event="Cycle", event_at="2026-12-17T12:00:00Z",
            nodes=(CascadeNode("a", "A", "player", "T"), CascadeNode("b", "B", "player", "T")),
            links=(
                CascadeLink("a", "b", "A affects B", "negative", "assumption"),
                CascadeLink("b", "a", "B affects A", "negative", "assumption"),
            ),
        )
        with self.assertRaises(ValueError):
            build_cascade_report(assessment)

    def test_missing_node_reference_is_rejected(self):
        assessment = CascadeAssessment(
            root_entity_id="a", event="Bad edge", event_at="2026-12-17T12:00:00Z",
            nodes=(CascadeNode("a", "A", "player", "T"),),
            links=(CascadeLink("a", "missing", "Unknown target", "unknown", "unknown"),),
        )
        with self.assertRaises(ValueError):
            build_cascade_report(assessment)

    def test_verified_edge_requires_source_and_observation_timestamp(self):
        assessment = CascadeAssessment(
            root_entity_id="a", event="Uncited edge", event_at="2026-12-17T12:00:00Z",
            nodes=(CascadeNode("a", "A", "player", "T"), CascadeNode("b", "B", "player", "T")),
            links=(CascadeLink("a", "b", "A affects B", "positive", "verified", source="official report"),),
        )
        with self.assertRaisesRegex(ValueError, "observed_at"):
            build_cascade_report(assessment)

    def test_verified_edge_requires_source(self):
        assessment = CascadeAssessment(
            root_entity_id="a", event="Missing source", event_at="2026-12-17T12:00:00Z",
            nodes=(CascadeNode("a", "A", "player", "T"), CascadeNode("b", "B", "player", "T")),
            links=(CascadeLink("a", "b", "A affects B", "positive", "verified", observed_at="2026-12-17T13:00:00Z"),),
        )
        with self.assertRaisesRegex(ValueError, "identify a source"):
            build_cascade_report(assessment)

    def test_verified_edge_must_be_observed_by_as_of_cutoff(self):
        assessment = CascadeAssessment(
            root_entity_id="a", event="Evidence after cutoff", event_at="2026-12-17T12:00:00Z",
            nodes=(CascadeNode("a", "A", "player", "T"), CascadeNode("b", "B", "player", "T")),
            links=(CascadeLink("a", "b", "A affects B", "positive", "verified", source="official report", observed_at="2026-12-17T21:00:00Z"),),
        )
        with self.assertRaisesRegex(ValueError, "after the as-of cutoff"):
            build_cascade_report(assessment, as_of="2026-12-17T20:00:00Z")

    def test_main_decision_report_includes_cascade_and_gates_empty_cascade(self):
        assessment = CascadeAssessment(
            root_entity_id="a", event="No links", event_at="2026-12-17T12:00:00Z",
            nodes=(CascadeNode("a", "A", "player", "T"),), links=(),
        )
        report = build_decision_report(Recommendation(
            player="Example Player", action="Start", rationale="Test", evidence=(),
            cascade_assessments=(assessment,),
        ))
        self.assertEqual(report["decision_status"], "incomplete_evidence")
        self.assertIn("player_team_cascade:impact_links", report["coverage"]["missing_categories"])


if __name__ == "__main__":
    unittest.main()
