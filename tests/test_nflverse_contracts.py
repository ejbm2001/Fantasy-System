import unittest
from datetime import datetime, timezone

from dna.nflverse_contracts import (
    NFLVERSE_CONTRACTS_URL, NflverseContractsAdapter, SOURCE_NAME,
)
from dna.models import EvidenceStatus

NOW = datetime(2026, 12, 18, 20, tzinfo=timezone.utc)
HEADER = (
    "player,position,team,is_active,year_signed,years,value,apy,guaranteed,"
    "gsis_id,otc_id\n"
)
ROW = "Example Player,WR,AAA,true,2024,4,80,20,50,00-0039999,12345\n"


class NflverseContractsAdapterTests(unittest.TestCase):
    def adapter(self, payload):
        calls = []
        def transport(url, headers, timeout):
            calls.append((url, headers, timeout))
            return payload
        return NflverseContractsAdapter(transport=transport, clock=lambda: NOW), calls

    def test_parses_documented_contract_columns_and_provenance(self):
        adapter, calls = self.adapter((HEADER + ROW).encode())
        records = adapter.fetch_records()
        self.assertEqual(len(records), 1)
        item = records[0]
        self.assertEqual(item.player_id, "00-0039999")
        self.assertEqual(item.total_value_usd, 80_000_000)
        self.assertEqual(item.apy_usd, 20_000_000)
        self.assertEqual(item.guaranteed_usd, 50_000_000)
        self.assertEqual(item.year_signed, 2024)
        self.assertEqual(item.evidence.status, EvidenceStatus.INFERRED)
        self.assertEqual(item.evidence.source, SOURCE_NAME)
        self.assertEqual(item.evidence.source_url, NFLVERSE_CONTRACTS_URL)
        self.assertEqual(calls[0][0], NFLVERSE_CONTRACTS_URL)
        self.assertEqual(calls[0][1]["Accept"], "text/csv")

    def test_otc_identity_fallback_when_gsis_missing(self):
        row = ROW.replace("00-0039999", "")
        adapter, _ = self.adapter((HEADER + row).encode())
        self.assertEqual(adapter.fetch_records()[0].player_id, "otc:12345")

    def test_duplicate_rows_are_deduplicated(self):
        adapter, _ = self.adapter((HEADER + ROW + ROW).encode())
        self.assertEqual(len(adapter.fetch_records()), 1)

    def test_missing_schema_fails_closed(self):
        adapter, _ = self.adapter(b"player,team\nA,AAA\n")
        with self.assertRaisesRegex(ValueError, "missing required columns"):
            adapter.fetch_records()

    def test_bad_financial_values_rejected(self):
        for bad in ("-1", "NaN", "inf", "abc"):
            row = ROW.replace(",80,20,50,", f",{bad},20,50,")
            adapter, _ = self.adapter((HEADER + row).encode())
            with self.subTest(value=bad), self.assertRaisesRegex(ValueError, "invalid nflverse contract row"):
                adapter.fetch_records()

    def test_guarantees_cannot_exceed_total_value(self):
        row = ROW.replace(",80,20,50,", ",80,20,90,")
        adapter, _ = self.adapter((HEADER + row).encode())
        with self.assertRaisesRegex(ValueError, "guaranteed value exceeds"):
            adapter.fetch_records()

    def test_year_granularity_is_preserved_without_fabricated_signing_date(self):
        adapter, _ = self.adapter((HEADER + ROW).encode())
        item = adapter.fetch_records()[0]
        self.assertEqual(item.year_signed, 2024)
        self.assertFalse(hasattr(item, "signed_at"))

    def test_naive_retrieval_clock_rejected(self):
        adapter, _ = self.adapter((HEADER + ROW).encode())
        adapter.clock = lambda: datetime(2026, 12, 18)
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            adapter.fetch_records()


if __name__ == "__main__":
    unittest.main()
