import unittest
from datetime import date, datetime, timedelta, timezone

from dna.contract_monitoring import (
    ContractChangeClass, ContractSnapshot, UsageWindow,
    compare_contract_usage, detect_contract_change,
)
from dna.contracts import ContractEventKind
from dna.models import EvidenceRecord, EvidenceStatus

NOW = datetime(2026, 12, 18, 20, tzinfo=timezone.utc)


def evidence(status=EvidenceStatus.VERIFIED):
    return EvidenceRecord("contract-src", status, "official team release", NOW,
                          "Contract terms announced", "https://example.test/source")


def snapshot(**changes):
    values = dict(
        player_id="player-1", player_name="Test Player", team="AAA",
        position="WR", signed_at=NOW, contract_type="Extension", years=4,
        total_value_usd=80000000, apy_usd=20000000, guaranteed_usd=50000000,
        free_agency_year=2030, evidence=evidence(),
    )
    values.update(changes)
    return ContractSnapshot(**values)


class ContractMonitoringTests(unittest.TestCase):
    def test_first_recorded_contract_is_flagged_but_not_projected(self):
        result = detect_contract_change(snapshot())
        self.assertEqual(result.change_class, ContractChangeClass.FIRST_RECORDED_DEAL)
        self.assertFalse(result.production_boost_hypothesis)
        self.assertEqual(result.event_kind, ContractEventKind.FIRST_RECORDED_DEAL)
        self.assertEqual(result.projection_effect, "not_estimated")

    def test_team_change_is_separate_from_raise(self):
        result = detect_contract_change(snapshot(team="BBB"), snapshot())
        self.assertEqual(result.change_class, ContractChangeClass.NEW_TEAM)
        self.assertEqual(result.event_kind, ContractEventKind.NEW_TEAM_CONTRACT)

    def test_extension_is_hypothesis_not_causal_claim(self):
        previous = snapshot(contract_type="Veteran", signed_at=NOW - timedelta(days=1))
        result = detect_contract_change(snapshot(), previous)
        self.assertEqual(result.change_class, ContractChangeClass.EXTENSION)
        self.assertIn("does not establish", result.reasons[1])

    def test_raise_requires_comparable_reported_apy(self):
        previous = snapshot(contract_type="Veteran", apy_usd=10000000,
                            signed_at=NOW - timedelta(days=1))
        result = detect_contract_change(snapshot(contract_type="Renegotiated"), previous)
        self.assertEqual(result.change_class, ContractChangeClass.COMPENSATION_INCREASE)

    def test_unverified_source_does_not_promote_boost_hypothesis(self):
        result = detect_contract_change(snapshot(evidence=evidence(EvidenceStatus.INFERRED)))
        self.assertFalse(result.production_boost_hypothesis)

    def test_duplicate_snapshot_is_ignored(self):
        self.assertIsNone(detect_contract_change(snapshot(), snapshot()))

    def test_mismatched_player_identity_is_rejected(self):
        with self.assertRaises(ValueError):
            detect_contract_change(snapshot(), snapshot(player_id="other"))

    def test_usage_comparison_is_descriptive_and_requires_samples(self):
        before = UsageWindow("pre", date(2026, 9, 1), date(2026, 10, 1), 4,
                             snaps_per_game=40, targets_per_game=5)
        after = UsageWindow("post", date(2026, 10, 2), date(2026, 11, 1), 4,
                            snaps_per_game=55, targets_per_game=7)
        result = compare_contract_usage("player-1", before, after)
        self.assertEqual(result.status, "descriptive_review_ready")
        self.assertEqual(result.metric_deltas["snaps_per_game"], 15)
        self.assertIn("causation", result.interpretation)

    def test_overlapping_windows_are_rejected(self):
        before = UsageWindow("pre", date(2026, 9, 1), date(2026, 10, 5), 4)
        after = UsageWindow("post", date(2026, 10, 5), date(2026, 11, 1), 4)
        with self.assertRaises(ValueError):
            compare_contract_usage("player-1", before, after)

    def test_small_sample_is_not_ready(self):
        before = UsageWindow("pre", date(2026, 9, 1), date(2026, 9, 20), 2,
                             targets_per_game=4)
        after = UsageWindow("post", date(2026, 9, 21), date(2026, 10, 10), 2,
                            targets_per_game=6)
        result = compare_contract_usage("player-1", before, after)
        self.assertEqual(result.status, "insufficient_data")


if __name__ == "__main__":
    unittest.main()
