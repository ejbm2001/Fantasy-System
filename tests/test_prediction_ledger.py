import unittest
from datetime import datetime, timezone

from dna.prediction_ledger import (
    LedgerConflictError,
    SQLitePredictionLedger,
    prediction_identity,
)

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)
LEAGUE = "470.l.131831"
TEAM = f"{LEAGUE}.t.1"
OPP = f"{LEAGUE}.t.2"
HASH = "a" * 64


class PredictionLedgerTests(unittest.TestCase):
    def setUp(self):
        self.ledger = SQLitePredictionLedger()

    def tearDown(self):
        self.ledger.close()

    def record(self, **overrides):
        values = dict(
            league_key=LEAGUE, team_key=TEAM, opponent_team_key=OPP,
            season=2026, week=16, predicted_score=120.5,
            predicted_win_probability=.63, model_version="dna-shadow-0.1",
            input_hash=HASH, confidence=.4, created_at=NOW,
        )
        values.update(overrides)
        return self.ledger.record_prediction(**values)

    def test_records_immutable_prediction_with_deterministic_identity(self):
        first = self.record()
        second = self.record()
        self.assertEqual(first.prediction_id, second.prediction_id)
        self.assertEqual(first.prediction_id, prediction_identity(
            LEAGUE, TEAM, OPP, 2026, 16, "dna-shadow-0.1", HASH
        ))

    def test_conflicting_prediction_cannot_overwrite_same_identity(self):
        self.record()
        with self.assertRaisesRegex(LedgerConflictError, "immutable content"):
            self.record(predicted_score=121.0)

    def test_rejects_cross_league_team_keys(self):
        with self.assertRaisesRegex(ValueError, "exact league"):
            self.record(team_key="470.l.1308208.t.1")

    def test_rejects_invalid_probability_and_hash(self):
        with self.assertRaisesRegex(ValueError, "between zero and one"):
            self.record(predicted_win_probability=1.2)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.record(input_hash="bad")

    def test_requires_timezone_aware_prediction_timestamp(self):
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            self.record(created_at=datetime(2026, 12, 19, 12))

    def test_records_outcome_and_calculates_calibration(self):
        prediction = self.record()
        self.ledger.record_outcome(
            prediction.prediction_id, actual_score=125.5, actual_win=True,
            source="yahoo-league-scoring", recorded_at=NOW,
        )
        summary = self.ledger.calibration_summary(league_key=LEAGUE)
        self.assertEqual(summary.sample_size, 1)
        self.assertEqual(summary.score_mae, 5.0)
        self.assertAlmostEqual(summary.brier_score, (.63 - 1) ** 2)
        self.assertEqual(summary.win_accuracy, 1.0)

    def test_outcome_is_immutable_without_explicit_correction(self):
        prediction = self.record()
        self.ledger.record_outcome(
            prediction.prediction_id, actual_score=125.5, actual_win=True,
            source="yahoo", recorded_at=NOW,
        )
        with self.assertRaisesRegex(LedgerConflictError, "correction_note"):
            self.ledger.record_outcome(
                prediction.prediction_id, actual_score=124.0, actual_win=False,
                source="yahoo", recorded_at=NOW,
            )

    def test_correction_is_append_only_and_latest_revision_drives_metrics(self):
        prediction = self.record()
        first = self.ledger.record_outcome(
            prediction.prediction_id, actual_score=125.5, actual_win=True,
            source="yahoo", recorded_at=NOW,
        )
        second = self.ledger.record_outcome(
            prediction.prediction_id, actual_score=124.0, actual_win=False,
            source="yahoo-corrected", recorded_at=NOW,
            correction_note="Provider corrected final score.",
        )
        self.assertEqual(first.revision, 1)
        self.assertEqual(second.revision, 2)
        summary = self.ledger.calibration_summary()
        self.assertEqual(summary.score_mae, 3.5)
        self.assertEqual(summary.win_accuracy, 0.0)

    def test_missing_outcome_is_not_fabricated(self):
        summary = self.ledger.calibration_summary()
        self.assertEqual(summary.sample_size, 0)
        self.assertIsNone(summary.score_mae)

    def test_calibration_is_isolated_between_two_leagues(self):
        first = self.record()
        second_league = "470.l.1308208"
        second = self.record(
            league_key=second_league,
            team_key=f"{second_league}.t.2",
            opponent_team_key=f"{second_league}.t.3",
            predicted_score=90.0,
            predicted_win_probability=.2,
            input_hash="b" * 64,
        )
        self.ledger.record_outcome(
            first.prediction_id, actual_score=125.5, actual_win=True,
            source="synthetic-league-a", recorded_at=NOW,
        )
        self.ledger.record_outcome(
            second.prediction_id, actual_score=80.0, actual_win=False,
            source="synthetic-league-b", recorded_at=NOW,
        )
        league_a = self.ledger.calibration_summary(league_key=LEAGUE)
        league_b = self.ledger.calibration_summary(league_key=second_league)
        combined = self.ledger.calibration_summary()
        self.assertEqual(league_a.sample_size, 1)
        self.assertEqual(league_b.sample_size, 1)
        self.assertEqual(combined.sample_size, 2)
        self.assertEqual(league_a.score_mae, 5.0)
        self.assertEqual(league_b.score_mae, 10.0)
        self.assertNotEqual(first.prediction_id, second.prediction_id)

    def test_outcome_requires_existing_prediction(self):
        with self.assertRaises(KeyError):
            self.ledger.record_outcome(
                "missing", actual_score=1, actual_win=False,
                source="yahoo", recorded_at=NOW,
            )


if __name__ == "__main__":
    unittest.main()
