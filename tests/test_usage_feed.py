"""Tests for explicit provider-neutral usage feed normalization."""
import unittest
from datetime import UTC, datetime, timedelta

from dna.models import EvidenceStatus
from dna.usage_feed import UsageFeedContract, normalize_usage_payload


class UsageFeedTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 16, 12, tzinfo=UTC)
        self.contract = UsageFeedContract(
            source_name="licensed_usage_fixture",
            records_path=("data", "players"),
            record_id_path=("record", "id"),
            player_name_path=("player", "name"),
            team_path=("team", "name"),
            game_id_path=("game", "id"),
            occurred_at_path=("game", "played_at"),
            observed_at_path=("record", "updated_at"),
            metric_paths={
                "snap_share": ("usage", "snap_share"),
                "target_share": ("usage", "target_share"),
                "carries_per_game": ("usage", "carries"),
            },
            licensed_access_confirmed=True,
            schema_reviewed=True,
        )

    def record(self, record_id="r1", *, played_at="2026-12-10T20:00:00Z",
               snap=0.7, target=0.2, carries=14):
        return {
            "record": {"id": record_id, "updated_at": "2026-12-10T21:00:00Z"},
            "player": {"name": "Example Back"},
            "team": {"name": "Example Team"},
            "game": {"id": "game-17", "played_at": played_at},
            "usage": {"snap_share": snap, "target_share": target, "carries": carries},
        }

    def payload(self, *records):
        return {"data": {"players": list(records)}}

    def test_explicit_mapping_normalizes_to_canonical_observation(self):
        result = normalize_usage_payload(self.payload(self.record()),
            contract=self.contract, retrieved_at=self.now, now=self.now)
        self.assertEqual(len(result.observations), 1)
        observation = result.observations[0]
        self.assertEqual(observation.player_name, "Example Back")
        self.assertEqual(observation.metrics["snap_share"], 0.7)
        self.assertEqual(observation.evidence.status, EvidenceStatus.VERIFIED)
        self.assertEqual(observation.evidence.source, "licensed_usage_fixture")

    def test_duplicate_provider_record_is_ignored(self):
        row = self.record()
        result = normalize_usage_payload(self.payload(row, row),
            contract=self.contract, retrieved_at=self.now, now=self.now)
        self.assertEqual(len(result.observations), 1)
        self.assertEqual(result.duplicates_ignored, 1)

    def test_conflicting_duplicate_provider_ids_reject_every_copy(self):
        first = self.record("conflict", snap=0.7)
        second = self.record("conflict", snap=0.9)
        result = normalize_usage_payload(self.payload(first, second),
            contract=self.contract, retrieved_at=self.now, now=self.now)
        self.assertEqual(len(result.observations), 0)
        self.assertEqual(len(result.rejected), 2)
        self.assertTrue(all("conflicting duplicate provider record ID" in item
                            for item in result.rejected))

    def test_negative_usage_metric_is_rejected(self):
        row = self.record("negative", snap=-0.1)
        result = normalize_usage_payload(self.payload(row),
            contract=self.contract, retrieved_at=self.now, now=self.now)
        self.assertEqual(len(result.observations), 0)
        self.assertEqual(len(result.rejected), 1)

    def test_stale_feed_is_unknown_not_verified(self):
        row = self.record()
        row["record"]["updated_at"] = "2026-11-25T20:00:00Z"
        result = normalize_usage_payload(self.payload(row),
            contract=self.contract, retrieved_at=self.now, now=self.now)
        self.assertEqual(result.observations[0].evidence.status, EvidenceStatus.UNKNOWN)

    def test_recently_retrieved_but_old_source_observation_is_stale(self):
        row = self.record()
        row["record"]["updated_at"] = "2026-11-25T20:00:00Z"
        result = normalize_usage_payload(self.payload(row),
            contract=self.contract, retrieved_at=self.now, now=self.now)
        self.assertEqual(result.observations[0].evidence.status, EvidenceStatus.UNKNOWN)

    def test_bad_row_is_rejected_without_discarding_valid_rows(self):
        bad = self.record("bad")
        bad["usage"]["snap_share"] = "70%"
        result = normalize_usage_payload(self.payload(bad, self.record("good")),
            contract=self.contract, retrieved_at=self.now, now=self.now)
        self.assertEqual(len(result.observations), 1)
        self.assertEqual(len(result.rejected), 1)
        self.assertIn("snap_share must be numeric", result.rejected[0])

    def test_unknown_mapping_path_fails_closed(self):
        bad_contract = UsageFeedContract(
            source_name="fixture", records_path=("missing",),
            record_id_path=("id",), player_name_path=("name",), team_path=("team",),
            game_id_path=("game",), occurred_at_path=("date",),
            observed_at_path=("updated",), metric_paths={"snap_share": ("snap",)},
            licensed_access_confirmed=True, schema_reviewed=True)
        with self.assertRaisesRegex(ValueError, "records_path did not resolve"):
            normalize_usage_payload({}, contract=bad_contract,
                retrieved_at=self.now, now=self.now)

    def test_license_and_schema_attestations_are_mandatory(self):
        with self.assertRaisesRegex(ValueError, "licensed_access_confirmed"):
            UsageFeedContract("fixture", (), ("id",), ("name",), ("team",),
                ("game",), ("date",), ("updated",), {"snap_share": ("snap",)},
                licensed_access_confirmed=False, schema_reviewed=True)
        with self.assertRaisesRegex(ValueError, "schema_reviewed"):
            UsageFeedContract("fixture", (), ("id",), ("name",), ("team",),
                ("game",), ("date",), ("updated",), {"snap_share": ("snap",)},
                licensed_access_confirmed=True, schema_reviewed=False)

    def test_future_timestamp_and_non_finite_metrics_are_rejected(self):
        future = self.record("future", played_at="2026-12-17T20:00:00Z")
        nonfinite = self.record("nan", snap=float("nan"))
        result = normalize_usage_payload(self.payload(future, nonfinite),
            contract=self.contract, retrieved_at=self.now, now=self.now)
        self.assertEqual(len(result.observations), 0)
        self.assertEqual(len(result.rejected), 2)

    def test_small_future_clock_skew_is_accepted_but_not_verified(self):
        row = self.record("future-clock")
        row["record"]["updated_at"] = "2026-12-16T12:05:00Z"
        result = normalize_usage_payload(self.payload(row),
            contract=self.contract,
            retrieved_at=self.now + timedelta(minutes=5), now=self.now)
        self.assertEqual(len(result.observations), 1)
        self.assertEqual(result.observations[0].evidence.status, EvidenceStatus.UNKNOWN)

    def test_missing_or_late_observed_timestamp_is_rejected(self):
        missing = self.record("missing")
        del missing["record"]["updated_at"]
        future = self.record("future-observed")
        future["record"]["updated_at"] = "2026-12-16T12:01:00Z"
        result = normalize_usage_payload(self.payload(missing, future),
            contract=self.contract, retrieved_at=self.now, now=self.now)
        self.assertEqual(len(result.observations), 0)
        self.assertEqual(len(result.rejected), 2)

    def test_bad_top_level_shape_rejected(self):
        with self.assertRaisesRegex(ValueError, "must be an array"):
            normalize_usage_payload({"data": {"players": {}}},
                contract=self.contract, retrieved_at=self.now, now=self.now)


if __name__ == "__main__":
    unittest.main()
