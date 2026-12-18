import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from dna.team_storyline import (
    TEAM_STORYLINE_CATEGORIES,
    TeamStorylineAssessment,
    TeamStorylineSignal,
)
from dna.team_storyline_ledger import persist_team_storyline_snapshot
from dna.warehouse import HistoricalWarehouse


CUTOFF = "2026-09-01T00:00:00Z"
CAPTURED = "2026-12-18T20:30:00Z"


def assessment(*, team_id="KC", finding_prefix="Preseason evidence"):
    signals = tuple(
        TeamStorylineSignal(
            category=category,
            finding=f"{finding_prefix}: {category}.",
            impact="neutral",
            status="verified",
            source="Authorized historical source",
            observed_at="2026-08-20T12:00:00Z",
            available_at="2026-08-20T12:05:00Z",
        )
        for category in TEAM_STORYLINE_CATEGORIES
    )
    return TeamStorylineAssessment(
        team_id=team_id,
        team_name=f"Team {team_id}",
        season=2026,
        preseason_cutoff=CUTOFF,
        signals=signals,
    )


class TeamStorylineLedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "dna.sqlite3"
        self.store = HistoricalWarehouse(self.path)

    def test_persists_a_historical_reconstruction_without_claiming_a_forecast(self):
        result = persist_team_storyline_snapshot(
            self.store, assessment(), captured_at=CAPTURED
        )
        self.assertEqual(result["recording_mode"], "historical_reconstruction")
        self.assertFalse(result["forecast_created"])
        self.assertEqual(len(result["payload_sha256"]), 64)

        with sqlite3.connect(self.path) as db:
            row = db.execute(
                "SELECT provider_id, source_event_id, retrieved_at, payload_json "
                "FROM source_snapshots WHERE snapshot_id=?",
                (result["snapshot_id"],),
            ).fetchone()
            forecast_count = db.execute(
                "SELECT COUNT(*) FROM prediction_forecasts"
            ).fetchone()[0]

        self.assertEqual(row[0], "dna_team_storyline")
        self.assertEqual(row[2], CAPTURED)
        payload = json.loads(row[3])
        self.assertEqual(payload["recording_mode"], "historical_reconstruction")
        self.assertEqual(payload["forecast_status"], "not_created")
        self.assertEqual(payload["assessment"]["team_id"], "KC")
        self.assertEqual(forecast_count, 0)

    def test_identical_retries_are_idempotent(self):
        first = persist_team_storyline_snapshot(
            self.store, assessment(), captured_at=CAPTURED
        )
        second = persist_team_storyline_snapshot(
            self.store, assessment(), captured_at=CAPTURED
        )
        self.assertEqual(first["snapshot_id"], second["snapshot_id"])
        self.assertEqual(first["payload_sha256"], second["payload_sha256"])
        with sqlite3.connect(self.path) as db:
            count = db.execute("SELECT COUNT(*) FROM source_snapshots").fetchone()[0]
        self.assertEqual(count, 1)

    def test_changed_content_requires_a_new_explicit_revision(self):
        first = persist_team_storyline_snapshot(
            self.store, assessment(), captured_at=CAPTURED
        )
        with self.assertRaisesRegex(ValueError, "Conflicting payload"):
            persist_team_storyline_snapshot(
                self.store,
                assessment(finding_prefix="Changed evidence"),
                captured_at=CAPTURED,
            )
        corrected = persist_team_storyline_snapshot(
            self.store,
            assessment(finding_prefix="Changed evidence"),
            captured_at=CAPTURED,
            revision=2,
        )
        self.assertNotEqual(first["snapshot_id"], corrected["snapshot_id"])
        with sqlite3.connect(self.path) as db:
            count = db.execute("SELECT COUNT(*) FROM source_snapshots").fetchone()[0]
        self.assertEqual(count, 2)

    def test_capture_cannot_precede_latest_evidence_availability(self):
        with self.assertRaisesRegex(ValueError, "cannot precede"):
            persist_team_storyline_snapshot(
                self.store,
                assessment(),
                captured_at="2026-08-20T12:04:00Z",
            )

    def test_timezone_is_required_for_capture_timestamp(self):
        with self.assertRaisesRegex(ValueError, "timezone"):
            persist_team_storyline_snapshot(
                self.store, assessment(), captured_at="2026-12-18T20:30:00"
            )

    def test_revision_must_be_a_positive_integer(self):
        for revision in (0, -1, True, 1.5):
            with self.subTest(revision=revision):
                with self.assertRaisesRegex(ValueError, "positive integer"):
                    persist_team_storyline_snapshot(
                        self.store,
                        assessment(),
                        captured_at=CAPTURED,
                        revision=revision,
                    )

    def test_snapshot_rows_remain_append_only(self):
        result = persist_team_storyline_snapshot(
            self.store, assessment(), captured_at=CAPTURED
        )
        with sqlite3.connect(self.path) as db:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute(
                    "UPDATE source_snapshots SET payload_json='{}' WHERE snapshot_id=?",
                    (result["snapshot_id"],),
                )
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute(
                    "DELETE FROM source_snapshots WHERE snapshot_id=?",
                    (result["snapshot_id"],),
                )


if __name__ == "__main__":
    unittest.main()
