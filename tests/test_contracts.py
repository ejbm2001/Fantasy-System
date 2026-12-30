import unittest
from datetime import UTC, datetime, timedelta

from dna.contracts import ContractEvent, ContractEventKind, assess_contract_event
from dna.models import EvidenceRecord, EvidenceStatus

NOW = datetime(2026, 12, 18, 20, 0, tzinfo=UTC)


def evidence(status=EvidenceStatus.VERIFIED, age_hours=1):
    return EvidenceRecord(
        evidence_id="src-1", status=status, source="official team release",
        retrieved_at=NOW - timedelta(hours=age_hours),
        statement="Player signed a contract extension.",
        source_url="https://example.test/contract",
    )


class ContractIntelligenceTests(unittest.TestCase):
    def make_event(self, kind, record=None):
        return ContractEvent(
            event_id="contract-1", player_name="Example Player", team="Example Team",
            kind=kind, occurred_at=NOW - timedelta(hours=1),
            evidence=(record or evidence(),), contract_details="Extension details verified.",
        )

    def test_extension_creates_hypothesis_not_projection(self):
        result = assess_contract_event(self.make_event(ContractEventKind.EXTENSION), now=NOW)
        self.assertTrue(result.production_boost_hypothesis)
        self.assertEqual(result.fantasy_impact_status, "not_estimated")
        self.assertEqual(result.probability_status, "not_calibrated")

    def test_contract_year_is_separate_motivation_signal(self):
        result = assess_contract_event(self.make_event(ContractEventKind.CONTRACT_YEAR), now=NOW)
        self.assertTrue(result.contract_year_motivation_hypothesis)
        self.assertFalse(result.production_boost_hypothesis)

    def test_incentive_and_shutdown_flags_are_separate(self):
        incentive = assess_contract_event(
            self.make_event(ContractEventKind.INCENTIVE_MILESTONE), now=NOW)
        shutdown = assess_contract_event(
            self.make_event(ContractEventKind.SHUTDOWN), now=NOW)
        self.assertTrue(incentive.incentive_pursuit_signal)
        self.assertTrue(shutdown.reduced_usage_or_shutdown_signal)

    def test_unverified_or_stale_evidence_blocks_signal_promotion(self):
        unverified = assess_contract_event(
            self.make_event(ContractEventKind.EXTENSION, evidence(EvidenceStatus.INFERRED)),
            now=NOW)
        stale = assess_contract_event(
            self.make_event(ContractEventKind.EXTENSION, evidence(age_hours=100)),
            now=NOW)
        self.assertFalse(unverified.production_boost_hypothesis)
        self.assertFalse(stale.production_boost_hypothesis)
        self.assertEqual(stale.evidence_status, EvidenceStatus.UNKNOWN)

    def test_future_dated_evidence_and_events_are_not_promoted(self):
        future_evidence = assess_contract_event(
            self.make_event(ContractEventKind.EXTENSION, evidence(age_hours=-1)),
            now=NOW,
        )
        self.assertFalse(future_evidence.production_boost_hypothesis)
        self.assertEqual(future_evidence.evidence_status, EvidenceStatus.UNKNOWN)

        future_event = ContractEvent(
            event_id="future", player_name="Example Player", team="Example Team",
            kind=ContractEventKind.EXTENSION, occurred_at=NOW + timedelta(hours=1),
            evidence=(evidence(),),
        )
        result = assess_contract_event(future_event, now=NOW)
        self.assertFalse(result.production_boost_hypothesis)
        self.assertIn("contract event timestamp is in the future", result.reasons)

    def test_naive_now_is_rejected(self):
        with self.assertRaises(ValueError):
            assess_contract_event(self.make_event(ContractEventKind.EXTENSION),
                                  now=datetime(2026, 12, 18))

    def test_negative_value_is_rejected(self):
        with self.assertRaises(ValueError):
            ContractEvent("x", "p", "t", ContractEventKind.RAISE, NOW,
                          (evidence(),), financial_value_usd=-1)


if __name__ == "__main__":
    unittest.main()
