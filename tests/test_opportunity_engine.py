import unittest

from dna.opportunity_engine import build_opportunity_report
from dna.intelligence import Recommendation, build_decision_report


AS_OF = "2026-12-17T20:00:00Z"


def injury(**overrides):
    row = dict(
        event_id="inj-1", event_type="injury_status", entity_type="player",
        entity_id="starter", entity_name="Starting RB", team_id="T1",
        team_name="Example", status="out", event_at="2026-12-17T15:00:00Z",
        retrieved_at="2026-12-17T15:05:00Z", observed_at="2026-12-17T15:04:00Z", related_entity_id=None,
        details={"position": "RB"},
    )
    row.update(overrides)
    return row


def promotion(**overrides):
    row = dict(
        event_id="depth-1", event_type="depth_chart_change", entity_type="player",
        entity_id="backup", entity_name="Backup RB", team_id="T1",
        team_name="Example", status="promoted", event_at="2026-12-17T15:10:00Z",
        retrieved_at="2026-12-17T15:15:00Z", observed_at="2026-12-17T15:14:00Z", related_entity_id="starter",
        details={"position": "RB"},
    )
    row.update(overrides)
    return row


def fact(metric, value, week, player="backup"):
    return dict(
        entity_id=player, metric=metric, value=value, season=2026, week=week,
        event_at=f"2026-12-{week:02d}T20:00:00Z",
        retrieved_at=f"2026-12-{week:02d}T23:00:00Z",
        observed_at=f"2026-12-{week:02d}T22:59:00Z",
    )


class OpportunityEngineTests(unittest.TestCase):
    def test_links_out_starter_to_promoted_same_position_backup(self):
        report = build_opportunity_report([injury(), promotion()], [], as_of=AS_OF)
        self.assertEqual(report["assessment_status"], "ready_for_human_review")
        self.assertEqual(report["replacement_candidates"][0]["candidate_player"], "Backup RB")

    def test_usage_history_is_summarized_without_projecting_future(self):
        facts = [fact("carries", 8, 14), fact("carries", 10, 15),
                 fact("snap_share", 42, 15), fact("targets", 3, 15)]
        report = build_opportunity_report([injury(), promotion()], facts, as_of=AS_OF)
        usage = report["replacement_candidates"][0]["historical_usage"]
        self.assertEqual(usage["games_observed"], 2)
        self.assertEqual(usage["metrics"]["carries"]["mean"], 9)
        self.assertNotIn("projected_points", usage)

    def test_questionable_or_doubtful_does_not_trigger_confirmed_absence(self):
        report = build_opportunity_report([injury(status="questionable"), promotion()], [], as_of=AS_OF)
        self.assertEqual(report["replacement_candidates"], [])
        self.assertEqual(report["assessment_status"], "incomplete_evidence")

    def test_wrong_team_or_position_is_not_linked(self):
        rows = [injury(), promotion(team_id="T2")]
        report = build_opportunity_report(rows, [], as_of=AS_OF)
        self.assertEqual(report["replacement_candidates"], [])
        self.assertEqual(len(report["unresolved_injuries"]), 1)
        rows = [injury(), promotion(details={"position": "WR"})]
        report = build_opportunity_report(rows, [], as_of=AS_OF)
        self.assertEqual(report["replacement_candidates"], [])

    def test_requires_explicit_replaced_player_link(self):
        report = build_opportunity_report(
            [injury(), promotion(related_entity_id=None)], [], as_of=AS_OF)
        self.assertEqual(report["replacement_candidates"], [])

    def test_future_retrieval_records_are_excluded(self):
        report = build_opportunity_report(
            [injury(), promotion(retrieved_at="2026-12-17T21:00:00Z")], [], as_of=AS_OF)
        self.assertEqual(report["replacement_candidates"], [])

    def test_future_event_is_excluded_even_if_ingested_early(self):
        report = build_opportunity_report(
            [injury(), promotion(event_at="2026-12-17T21:00:00Z")], [], as_of=AS_OF)
        self.assertEqual(report["replacement_candidates"], [])

    def test_usage_after_cutoff_is_excluded_by_retrieval_time(self):
        facts = [fact("carries", 20, 15)]
        facts[0]["retrieved_at"] = "2026-12-17T21:00:00Z"
        report = build_opportunity_report([injury(), promotion()], facts, as_of=AS_OF)
        self.assertEqual(report["replacement_candidates"][0]["historical_usage"]["games_observed"], 0)

    def test_usage_from_future_game_is_excluded_even_if_retrieved_early(self):
        facts = [fact("carries", 20, 15)]
        facts[0]["event_at"] = "2026-12-17T21:00:00Z"
        report = build_opportunity_report([injury(), promotion()], facts, as_of=AS_OF)
        self.assertEqual(report["replacement_candidates"][0]["historical_usage"]["games_observed"], 0)

    def test_observation_timestamp_after_cutoff_is_excluded(self):
        facts = [fact("carries", 20, 15)]
        facts[0]["observed_at"] = "2026-12-17T21:00:00Z"
        report = build_opportunity_report([injury(), promotion()], facts, as_of=AS_OF)
        self.assertEqual(report["replacement_candidates"][0]["historical_usage"]["games_observed"], 0)

    def test_missing_observation_timestamp_is_excluded(self):
        row = injury()
        row.pop("observed_at")
        report = build_opportunity_report([row, promotion()], [], as_of=AS_OF)
        self.assertEqual(report["replacement_candidates"], [])

    def test_conflicting_game_timestamps_fail_closed(self):
        facts = [fact("carries", 8, 15), fact("targets", 2, 15)]
        facts[1]["event_at"] = "2026-12-15T21:00:00Z"
        with self.assertRaisesRegex(ValueError, "conflicting event timestamps"):
            build_opportunity_report([injury(), promotion()], facts, as_of=AS_OF)

    def test_conflicting_duplicate_usage_values_fail_closed(self):
        facts = [fact("carries", 8, 15), fact("carries", 12, 15)]
        with self.assertRaisesRegex(ValueError, "conflicting usage values"):
            build_opportunity_report([injury(), promotion()], facts, as_of=AS_OF)

    def test_non_finite_or_negative_usage_values_fail_closed(self):
        for value in (float("nan"), float("inf"), -1):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "finite and non-negative"):
                    build_opportunity_report(
                        [injury(), promotion()], [fact("carries", value, 15)], as_of=AS_OF)

    def test_unknown_missing_metrics_are_not_zero(self):
        report = build_opportunity_report([injury(), promotion()], [], as_of=AS_OF)
        metrics = report["replacement_candidates"][0]["historical_usage"]["metrics"]
        self.assertEqual(metrics, {})

    def test_injury_without_replacement_is_visible_and_blocks_readiness(self):
        report = build_opportunity_report([injury()], [], as_of=AS_OF)
        self.assertEqual(report["assessment_status"], "incomplete_evidence")
        self.assertEqual(len(report["unresolved_injuries"]), 1)

    def test_opportunity_assessment_is_embedded_in_decision_report(self):
        opportunity = build_opportunity_report([injury(), promotion()], [], as_of=AS_OF)
        report = build_decision_report(Recommendation(
            player="Backup RB", action="Evaluate waiver add",
            rationale="Review linked replacement opportunity.", evidence=(),
            opportunity_assessment=opportunity,
        ))
        self.assertEqual(report["player_opportunity_assessment"]["assessment_status"],
                         "ready_for_human_review")

    def test_incomplete_opportunity_assessment_blocks_decision_readiness(self):
        opportunity = build_opportunity_report([injury()], [], as_of=AS_OF)
        report = build_decision_report(Recommendation(
            player="Backup RB", action="Evaluate waiver add",
            rationale="No explicit replacement link.", evidence=(),
            opportunity_assessment=opportunity,
        ))
        self.assertIn("player_opportunity:incomplete_evidence",
                      report["coverage"]["missing_categories"])

    def test_invalid_timezone_and_window_are_rejected(self):
        with self.assertRaises(ValueError):
            build_opportunity_report([], [], as_of="2026-12-17T20:00:00")
        with self.assertRaises(ValueError):
            build_opportunity_report([], [], as_of=AS_OF, max_games=0)


if __name__ == "__main__":
    unittest.main()
