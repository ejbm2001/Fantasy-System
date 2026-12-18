import unittest

from dna.intelligence import Recommendation, build_decision_report
from dna.opponent_counter import (
    DefensiveAdjustment, OffensiveCounter, build_opponent_counter_report,
)

AS_OF = "2026-12-17T20:00:00Z"


def adjustment(**overrides):
    values = dict(
        adjustment_id="adj-1", game_id="game-1", offense_team_id="OFF",
        defense_team_id="DEF", trigger_event_id="inj-1",
        trigger_description="Lead RB unavailable; backup elevated.",
        response_type="box_count", response_description="Defense increased box defenders.",
        effect_on_offense="disadvantage", status="verified",
        source="https://film-review.example/game-1",
        observed_at="2026-12-17T16:00:00Z", retrieved_at="2026-12-17T16:10:00Z",
        affected_entity_ids=("backup-rb", "quarterback"),
        comparison_window="Before/after trigger in game-1", sample_size=18,
        confidence=0.82,
    )
    values.update(overrides)
    return DefensiveAdjustment(**values)


def counter(**overrides):
    values = dict(
        counter_id="counter-1", adjustment_id="adj-1", game_id="game-1",
        offense_team_id="OFF", countermeasure="Used more perimeter motion and quick throws.",
        mechanism="Moved box defenders laterally and reduced time to pressure.",
        effect_on_offense="advantage", status="verified",
        source="https://film-review.example/game-1",
        observed_at="2026-12-17T16:20:00Z", retrieved_at="2026-12-17T16:25:00Z",
        affected_entity_ids=("slot-wr", "tight-end"), sample_size=9, confidence=0.74,
    )
    values.update(overrides)
    return OffensiveCounter(**values)


class OpponentCounterTests(unittest.TestCase):
    def test_links_defensive_response_to_observed_offensive_counter(self):
        report = build_opponent_counter_report((adjustment(),), (counter(),), as_of=AS_OF)
        self.assertEqual(report["assessment_status"], "ready_for_human_review")
        self.assertEqual(report["adjustment_chains"][0]["chain_status"], "verified_countermeasure_observed")
        self.assertEqual(report["coverage"]["countermeasure_coverage"], 1.0)

    def test_missing_countermeasure_blocks_readiness(self):
        report = build_opponent_counter_report((adjustment(),), (), as_of=AS_OF)
        self.assertEqual(report["assessment_status"], "incomplete_evidence")
        self.assertEqual(report["unresolved_adjustments"], ["adj-1"])

    def test_unknown_is_not_assumed_to_be_a_successful_counter(self):
        unknown = counter(status="unknown", effect_on_offense="unknown")
        report = build_opponent_counter_report((adjustment(),), (unknown,), as_of=AS_OF)
        self.assertEqual(report["adjustment_chains"][0]["chain_status"], "unverified_countermeasure_recorded")
        self.assertEqual(report["assessment_status"], "incomplete_evidence")
        self.assertEqual(report["adjustment_chains"][0]["offensive_countermeasures"][0]["status"], "unknown")

    def test_rejects_future_retrieval(self):
        with self.assertRaises(ValueError):
            build_opponent_counter_report((adjustment(retrieved_at="2026-12-17T21:00:00Z"),),
                                          (), as_of=AS_OF)

    def test_rejects_naive_timestamps(self):
        with self.assertRaises(ValueError):
            build_opponent_counter_report((adjustment(observed_at="2026-12-17T16:00:00"),),
                                          (counter(),), as_of=AS_OF)

    def test_rejects_team_and_game_identity_mismatch(self):
        with self.assertRaises(ValueError):
            build_opponent_counter_report((adjustment(),),
                                          (counter(offense_team_id="OTHER"),), as_of=AS_OF)

    def test_rejects_countermeasure_before_defensive_adjustment(self):
        with self.assertRaises(ValueError):
            build_opponent_counter_report((adjustment(),),
                (counter(observed_at="2026-12-17T15:00:00Z"),), as_of=AS_OF)

    def test_rejects_orphan_countermeasure(self):
        report = build_opponent_counter_report((adjustment(),),
            (counter(adjustment_id="missing"),), as_of=AS_OF)
        self.assertEqual(report["orphan_countermeasure_ids"], ["counter-1"])
        self.assertEqual(report["assessment_status"], "incomplete_evidence")

    def test_rejects_duplicate_ids(self):
        with self.assertRaises(ValueError):
            build_opponent_counter_report((adjustment(), adjustment(adjustment_id="adj-1")),
                                          (counter(),), as_of=AS_OF)
        with self.assertRaises(ValueError):
            build_opponent_counter_report((adjustment(),),
                                          (counter(), counter(counter_id="counter-1")), as_of=AS_OF)

    def test_requires_valid_confidence_and_sample(self):
        with self.assertRaises(ValueError):
            build_opponent_counter_report((adjustment(confidence=1.1),), (), as_of=AS_OF)
        with self.assertRaises(ValueError):
            build_opponent_counter_report((adjustment(sample_size=-1),), (), as_of=AS_OF)

    def test_multiple_counters_preserve_distinct_impacts(self):
        second = counter(counter_id="counter-2", countermeasure="Tight end chip then release.",
                         effect_on_offense="neutral", status="projected",
                         observed_at="2026-12-17T16:30:00Z", retrieved_at="2026-12-17T16:35:00Z")
        report = build_opponent_counter_report((adjustment(),), (counter(), second), as_of=AS_OF)
        self.assertEqual(len(report["adjustment_chains"][0]["offensive_countermeasures"]), 2)
        self.assertEqual(report["adjustment_chains"][0]["offensive_countermeasures"][1]["effect_on_offense"], "neutral")

    def test_opponent_counter_report_is_embedded_in_decision_report(self):
        report = build_decision_report(Recommendation(
            player="Example RB", action="Review matchup",
            rationale="Assess opponent response.", evidence=(),
            defensive_adjustments=(adjustment(),), offensive_counters=(counter(),),
            opponent_counter_as_of=AS_OF,
        ))
        self.assertEqual(
            report["opponent_counter_adjustment_assessment"]["assessment_status"],
            "ready_for_human_review",
        )

    def test_incomplete_opponent_counter_chain_blocks_decision_readiness(self):
        report = build_decision_report(Recommendation(
            player="Example RB", action="Review matchup",
            rationale="Defensive adjustment has no observed answer.", evidence=(),
            defensive_adjustments=(adjustment(),), offensive_counters=(),
            opponent_counter_as_of=AS_OF,
        ))
        self.assertIn(
            "opponent_counter_adjustments:incomplete_evidence",
            report["coverage"]["missing_categories"],
        )

    def test_no_adjustments_is_incomplete_not_clear(self):
        report = build_opponent_counter_report((), (), as_of=AS_OF)
        self.assertEqual(report["assessment_status"], "incomplete_evidence")
        self.assertEqual(report["coverage"]["countermeasure_coverage"], 0.0)


if __name__ == "__main__":
    unittest.main()
