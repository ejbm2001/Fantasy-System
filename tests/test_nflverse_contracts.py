import unittest
import tempfile
from pathlib import Path
from datetime import datetime, timezone

from dna.nflverse_contracts import (
    NFLVERSE_CONTRACTS_URL, NflverseContractsAdapter, SOURCE_NAME,
    SQLiteContractHistoryStore, refresh_contract_history, normalize_contract_history,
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
        self.assertIn("parquet", calls[0][1]["Accept"])


    def test_parses_current_parquet_contract_release(self):
        import io
        import pyarrow as pa
        import pyarrow.parquet as pq

        payload = io.BytesIO()
        table = pa.Table.from_pylist([{
            "player": "Example Player",
            "position": "WR",
            "team": "AAA",
            "is_active": True,
            "year_signed": 2024,
            "years": 4,
            "value": 80.0,
            "apy": 20.0,
            "guaranteed": 50.0,
            "gsis_id": "00-0039999",
            "otc_id": 12345,
            "season_history": [],
            "contract_history": [{
                "team": "AAA", "contract_type": "Extension", "status": "Active",
                "year_signed": 2024, "yrs": 4, "total": 80.0, "apy": 20.0,
                "guarantees": 50.0, "amount_earned": 10.0,
                "percent_earned": 0.125, "effective_apy": 2.5,
            }],
        }])
        pq.write_table(table, payload)
        adapter, calls = self.adapter(payload.getvalue())
        records = adapter.fetch_records()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].player_id, "00-0039999")
        self.assertEqual(records[0].total_value_usd, 80_000_000)
        self.assertTrue(records[0].is_active)
        self.assertEqual(records[0].contract_history[0]["contract_type"], "Extension")
        self.assertEqual(records[0].contract_history[0]["status"], "Active")
        events = normalize_contract_history(records)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].contract_type, "Extension")
        self.assertEqual(events[0].status, "Active")
        self.assertEqual(events[0].year_signed, 2024)
        self.assertEqual(events[0].total_value_usd, 80_000_000)
        self.assertTrue(events[0].is_active)
        self.assertIn("year-only", events[0].evidence.statement)
        self.assertFalse(hasattr(events[0], "signed_at"))
        with tempfile.TemporaryDirectory() as directory:
            store = SQLiteContractHistoryStore(str(Path(directory) / "contracts.sqlite"))
            store.upsert_many(records, seen_at=NOW)
            store.upsert_events(events, seen_at=NOW)
            stored_events = store.list_events()
            store.close()
        self.assertEqual(stored_events[0]["contract_type"], "Extension")
        self.assertEqual(stored_events[0]["year_signed"], 2024)
        self.assertIn("year-only", stored_events[0]["statement"])
        self.assertIn("parquet", calls[0][1]["Accept"])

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

    def test_guarantees_exceeding_total_are_preserved_with_quality_flag(self):
        row = ROW.replace(",80,20,50,", ",80,20,90,")
        adapter, _ = self.adapter((HEADER + row).encode())
        record = adapter.fetch_records()[0]
        self.assertEqual(record.guaranteed_usd, 90_000_000)
        self.assertIn("reported_guarantees_exceed_total_value", record.data_quality_flags)
        self.assertIn("Data-quality warning", record.evidence.statement)


    def test_future_signing_year_is_preserved_with_quality_flag(self):
        row = ROW.replace(",2024,", ",2030,")
        adapter, _ = self.adapter((HEADER + row).encode())
        record = adapter.fetch_records()[0]
        self.assertEqual(record.year_signed, 2030)
        self.assertIn("reported_signing_year_is_in_future", record.data_quality_flags)


    def test_unknown_legacy_signing_year_is_flagged_not_fabricated(self):
        row = ROW.replace(",2024,", ",0,")
        adapter, _ = self.adapter((HEADER + row).encode())
        record = adapter.fetch_records()[0]
        self.assertEqual(record.year_signed, 0)
        self.assertIn("reported_signing_year_is_invalid_or_unknown", record.data_quality_flags)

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


    def test_refresh_persists_history_and_deduplicates_repeated_backfill(self):
        adapter, _ = self.adapter((HEADER + ROW).encode())
        with tempfile.TemporaryDirectory() as directory:
            store = SQLiteContractHistoryStore(str(Path(directory) / "contracts.sqlite"))
            first = refresh_contract_history(adapter, store)
            second = refresh_contract_history(adapter, store)
            rows = store.list_records()
            events = store.list_events()
            store.close()
        self.assertEqual(first.records_fetched, 1)
        self.assertEqual(second.records_stored, 1)
        self.assertEqual(first.events_fetched, 1)
        self.assertEqual(second.events_stored, 1)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["occurrence_count"], 2)
        self.assertEqual(rows[0]["evidence_status"], "inferred")
        self.assertEqual(rows[0]["data_quality_flags"], "[]")
        self.assertEqual(rows[0]["first_seen_at"], NOW.isoformat())
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["occurrence_count"], 2)
        self.assertEqual(events[0]["year_signed"], 2024)
        self.assertEqual(events[0]["evidence_status"], "inferred")

    def test_store_rejects_naive_seen_timestamp(self):
        adapter, _ = self.adapter((HEADER + ROW).encode())
        records = adapter.fetch_records()
        with tempfile.TemporaryDirectory() as directory:
            store = SQLiteContractHistoryStore(str(Path(directory) / "contracts.sqlite"))
            with self.assertRaisesRegex(ValueError, "timezone-aware"):
                store.upsert_many(records, seen_at=datetime(2026, 12, 18))
            store.close()

    def test_store_rejects_invalid_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SQLiteContractHistoryStore(str(Path(directory) / "contracts.sqlite"))
            with self.assertRaises(ValueError):
                store.list_records(limit=0)
            store.close()

if __name__ == "__main__":
    unittest.main()
