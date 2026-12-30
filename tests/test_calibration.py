import unittest

from dna.calibration import ForecastRecord, OutcomeObservation, build_calibration_report


AS_OF = "2026-12-17T20:00:00Z"


def binary(fid, probability, category="start_sit"):
    return ForecastRecord(fid, "2026-12-17T12:00:00Z", "p-1", "Player One",
                          category, "binary", "Outperforms replacement", probability=probability)


def outcome(oid, fid, actual, **kwargs):
    values = dict(outcome_id=oid, forecast_id=fid, observed_at="2026-12-17T19:00:00Z",
                  status="verified", source="official_box_score", actual_binary=actual)
    values.update(kwargs)
    return OutcomeObservation(**values)


class CalibrationTests(unittest.TestCase):
    def test_brier_and_log_loss_are_computed(self):
        report = build_calibration_report((binary("f1", 0.8),),
                                          (outcome("o1", "f1", True),), as_of=AS_OF)
        self.assertEqual(report["binary_metrics"]["brier_score"], 0.04)
        self.assertIsNotNone(report["binary_metrics"]["log_loss"])

    def test_numeric_projection_error_is_computed(self):
        forecast = ForecastRecord("f1", "2026-12-17T12:00:00Z", "p1", "Player",
                                  "player_projection", "numeric", "Fantasy points",
                                  predicted_value=18.5, unit="points")
        result = OutcomeObservation("o1", "f1", "2026-12-17T19:00:00Z",
                                    "verified", "official_box_score",
                                    actual_value=14.0, unit="points")
        report = build_calibration_report((forecast,), (result,), as_of=AS_OF)
        self.assertEqual(report["numeric_metrics"]["mae"], 4.5)
        self.assertEqual(report["numeric_metrics"]["mean_error"], 4.5)

    def test_unverified_outcomes_are_not_scored(self):
        row = OutcomeObservation("o1", "f1", "2026-12-17T19:00:00Z", "unknown")
        report = build_calibration_report((binary("f1", 0.7),), (row,), as_of=AS_OF)
        self.assertEqual(report["resolved_count"], 0)

    def test_future_outcome_is_rejected(self):
        row = outcome("o1", "f1", True, observed_at="2026-12-18T19:00:00Z")
        report = build_calibration_report((binary("f1", 0.7),), (row,), as_of=AS_OF)
        self.assertEqual(report["rejected_outcomes"][0]["reason"], "future_outcome")

    def test_orphan_and_duplicate_outcomes_are_rejected(self):
        rows = (outcome("o1", "f1", True), outcome("o2", "f1", False),
                outcome("o3", "missing", True))
        report = build_calibration_report((binary("f1", 0.7),), rows, as_of=AS_OF)
        reasons = {x["reason"] for x in report["rejected_outcomes"]}
        self.assertIn("forecast_already_resolved", reasons)
        self.assertIn("unknown_forecast", reasons)
        self.assertEqual(report["resolved_count"], 1)

    def test_forecast_ids_must_be_unique(self):
        with self.assertRaises(ValueError):
            build_calibration_report((binary("f1", 0.7), binary("f1", 0.8)), (),
                                     as_of=AS_OF)

    def test_forecast_is_not_valid_without_timezone(self):
        forecast = binary("f1", 0.7)
        forecast = ForecastRecord("f1", "2026-12-17T12:00:00", "p1", "Player",
                                  "category", "binary", "event", probability=0.7)
        with self.assertRaises(ValueError):
            build_calibration_report((forecast,), (), as_of=AS_OF)

    def test_confidence_bounds_are_enforced(self):
        with self.assertRaises(ValueError):
            build_calibration_report((binary("f1", 1.1),), (), as_of=AS_OF)

    def test_verified_outcomes_require_source(self):
        row = outcome("o1", "f1", True, source=None)
        with self.assertRaises(ValueError):
            build_calibration_report((binary("f1", 0.7),), (row,), as_of=AS_OF)

    def test_non_finite_binary_probability_is_rejected(self):
        for probability in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(probability=probability):
                with self.assertRaises(ValueError):
                    build_calibration_report((binary("f1", probability),), (), as_of=AS_OF)

    def test_non_finite_numeric_forecast_and_actual_are_rejected(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=value):
                forecast = ForecastRecord(
                    "f1", "2026-12-17T12:00:00Z", "p1", "Player",
                    "player_projection", "numeric", "Fantasy points",
                    predicted_value=value, unit="points",
                )
                with self.assertRaises(ValueError):
                    build_calibration_report((forecast,), (), as_of=AS_OF)

        forecast = ForecastRecord(
            "f1", "2026-12-17T12:00:00Z", "p1", "Player",
            "player_projection", "numeric", "Fantasy points",
            predicted_value=18.0, unit="points",
        )
        for value in (float("nan"), float("inf"), float("-inf")):
            row = OutcomeObservation(
                "o1", "f1", "2026-12-17T19:00:00Z", "verified",
                "official_box_score", actual_value=value, unit="points",
            )
            with self.subTest(actual=value), self.assertRaises(ValueError):
                build_calibration_report((forecast,), (row,), as_of=AS_OF)

    def test_outcome_cannot_precede_forecast_issue_time(self):
        row = outcome("o1", "f1", True, observed_at="2026-12-17T11:59:59Z")
        with self.assertRaisesRegex(ValueError, "before its forecast"):
            build_calibration_report((binary("f1", 0.7),), (row,), as_of=AS_OF)

    def test_numeric_forecast_requires_matching_outcome_unit(self):
        forecast = ForecastRecord(
            "f1", "2026-12-17T12:00:00Z", "p1", "Player",
            "player_projection", "numeric", "Fantasy points",
            predicted_value=18.0, unit="points",
        )
        for unit in (None, "touchdowns"):
            row = OutcomeObservation(
                "o1", "f1", "2026-12-17T19:00:00Z", "verified",
                "official_box_score", actual_value=14.0, unit=unit,
            )
            with self.subTest(unit=unit), self.assertRaisesRegex(ValueError, "units"):
                build_calibration_report((forecast,), (row,), as_of=AS_OF)

    def test_binary_outcome_requires_a_boolean(self):
        row = outcome("o1", "f1", 1)
        with self.assertRaisesRegex(ValueError, "boolean"):
            build_calibration_report((binary("f1", 0.7),), (row,), as_of=AS_OF)

    def test_main_decision_report_embeds_calibration_metrics(self):
        from dna.intelligence import Recommendation, build_decision_report
        report = build_decision_report(Recommendation(
            player="Player One", action="Start", rationale="Test", evidence=(),
            prediction_forecasts=(binary("f1", 0.8),),
            prediction_outcomes=(outcome("o1", "f1", True),),
            calibration_as_of=AS_OF,
        ))
        self.assertEqual(report["prediction_calibration"]["binary_metrics"]["count"], 1)

    def test_calibration_requires_as_of_when_records_supplied(self):
        from dna.intelligence import Recommendation, build_decision_report
        with self.assertRaises(ValueError):
            build_decision_report(Recommendation(
                player="Player One", action="Start", rationale="Test", evidence=(),
                prediction_forecasts=(binary("f1", 0.8),),
            ))

    def test_calibration_bins_and_category_metrics(self):
        forecasts = (binary("f1", 0.8), binary("f2", 0.8), binary("f3", 0.2))
        outcomes = (outcome("o1", "f1", True), outcome("o2", "f2", False),
                    outcome("o3", "f3", False))
        report = build_calibration_report(forecasts, outcomes, as_of=AS_OF)
        self.assertEqual(report["by_category"]["start_sit"]["binary_count"], 3)
        self.assertEqual(sum(x["count"] for x in report["calibration_bins"]), 3)

    def test_binary_calibration_is_blocked_by_default_small_sample_gate(self):
        report = build_calibration_report(
            (binary("f1", 0.8),),
            (outcome("o1", "f1", True),),
            as_of=AS_OF,
        )
        self.assertEqual(report["calibration_readiness"]["status"], "insufficient_sample")
        self.assertFalse(report["calibration_readiness"]["may_adjust_model_probabilities"])

    def test_binary_calibration_reports_wilson_intervals_and_requires_temporal_validation(self):
        report = build_calibration_report(
            (binary("f1", 0.8),),
            (outcome("o1", "f1", True),),
            as_of=AS_OF,
            minimum_binary_sample=30,
        )
        self.assertEqual(report["calibration_readiness"]["status"], "insufficient_sample")
        interval = report["calibration_bins"][0]["observed_frequency_wilson_95_ci"]
        self.assertEqual(len(interval), 2)
        self.assertLessEqual(interval[0], interval[1])
        self.assertTrue(report["calibration_bins"][0]["descriptive_only"])

    def test_minimum_binary_sample_cannot_be_set_below_30(self):
        with self.assertRaisesRegex(ValueError, "at least 30"):
            build_calibration_report((), (), as_of=AS_OF, minimum_binary_sample=10)


    def test_binary_calibration_uses_chronological_last_30_percent_holdout(self):
        from datetime import UTC, datetime, timedelta

        start = datetime(2026, 1, 1, 12, tzinfo=UTC)
        forecasts = []
        outcomes = []
        for index in range(100):
            issued = start + timedelta(days=index)
            forecast_id = f"chron-{index:03d}"
            forecasts.append(ForecastRecord(
                forecast_id,
                issued.isoformat(),
                "matchup-1",
                "Matchup One",
                "matchup_win",
                "binary",
                "User team wins",
                probability=0.6,
                model_version="model-v1",
            ))
            outcomes.append(OutcomeObservation(
                f"outcome-{index:03d}",
                forecast_id,
                (issued + timedelta(hours=4)).isoformat(),
                "verified",
                "official_result",
                actual_binary=index % 2 == 0,
            ))
        report = build_calibration_report(
            tuple(forecasts),
            tuple(outcomes),
            as_of=(start + timedelta(days=110)).isoformat(),
        )
        temporal = report["chronological_validation"]
        self.assertEqual(temporal["status"], "evaluated_descriptive_only")
        self.assertEqual(temporal["training_count"], 70)
        self.assertEqual(temporal["holdout_count"], 30)
        self.assertIsNotNone(temporal["brier_score"])
        self.assertIsNotNone(temporal["log_loss"])
        self.assertEqual(
            report["calibration_readiness"]["status"],
            "temporal_holdout_evaluated_descriptive_only",
        )
        self.assertFalse(report["calibration_readiness"]["may_adjust_model_probabilities"])

    def test_chronological_holdout_remains_blocked_without_minimum_sample(self):
        forecasts = tuple(binary(f"small-{i}", 0.6) for i in range(40))
        outcomes = tuple(outcome(f"small-o-{i}", f"small-{i}", i % 2 == 0) for i in range(40))
        report = build_calibration_report(
            forecasts,
            outcomes,
            as_of=AS_OF,
            minimum_binary_sample=100,
        )
        self.assertEqual(
            report["chronological_validation"]["status"],
            "insufficient_temporal_sample",
        )
        self.assertEqual(
            report["calibration_readiness"]["status"],
            "insufficient_sample",
        )


    def test_binary_calibration_is_separated_by_model_version(self):
        from datetime import UTC, datetime, timedelta

        start = datetime(2026, 1, 1, 12, tzinfo=UTC)
        forecasts = []
        outcomes = []
        for version_index, version in enumerate(("model-a", "model-b")):
            for index in range(100):
                issued = start + timedelta(days=version_index * 120 + index)
                forecast_id = f"{version}-{index:03d}"
                forecasts.append(ForecastRecord(
                    forecast_id,
                    issued.isoformat(),
                    "matchup-1",
                    "Matchup One",
                    "matchup_win",
                    "binary",
                    "User team wins",
                    probability=0.6,
                    model_version=version,
                ))
                outcomes.append(OutcomeObservation(
                    f"outcome-{forecast_id}",
                    forecast_id,
                    (issued + timedelta(hours=4)).isoformat(),
                    "verified",
                    "official_result",
                    actual_binary=index % 2 == 0,
                ))
        report = build_calibration_report(
            tuple(forecasts),
            tuple(outcomes),
            as_of=(start + timedelta(days=250)).isoformat(),
        )
        self.assertEqual(report["calibration_readiness"]["status"],
                         "all_model_versions_temporal_holdout_evaluated_descriptive_only")
        self.assertEqual(set(report["by_model_version"]), {"model-a", "model-b"})
        for version in ("model-a", "model-b"):
            temporal = report["by_model_version"][version]["chronological_validation"]
            self.assertEqual(temporal["training_count"], 70)
            self.assertEqual(temporal["holdout_count"], 30)
        self.assertIsNone(report["chronological_validation"]["brier_score"])

    def test_total_sample_cannot_hide_underpowered_model_version(self):
        from datetime import UTC, datetime, timedelta

        start = datetime(2026, 1, 1, 12, tzinfo=UTC)
        forecasts = []
        outcomes = []
        for version_index, version in enumerate(("model-a", "model-b")):
            for index in range(50):
                issued = start + timedelta(days=version_index * 60 + index)
                forecast_id = f"{version}-{index:03d}"
                forecasts.append(ForecastRecord(
                    forecast_id,
                    issued.isoformat(),
                    "matchup-1",
                    "Matchup One",
                    "matchup_win",
                    "binary",
                    "User team wins",
                    probability=0.6,
                    model_version=version,
                ))
                outcomes.append(OutcomeObservation(
                    f"outcome-{forecast_id}",
                    forecast_id,
                    (issued + timedelta(hours=4)).isoformat(),
                    "verified",
                    "official_result",
                    actual_binary=index % 2 == 0,
                ))
        report = build_calibration_report(
            tuple(forecasts),
            tuple(outcomes),
            as_of=(start + timedelta(days=130)).isoformat(),
        )
        self.assertEqual(report["binary_metrics"]["count"], 100)
        self.assertEqual(
            report["calibration_readiness"]["status"],
            "insufficient_per_model_version_sample",
        )
        self.assertFalse(report["calibration_readiness"]["may_adjust_model_probabilities"])


if __name__ == "__main__":
    unittest.main()
