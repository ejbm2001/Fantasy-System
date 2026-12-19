import json
import unittest
from datetime import datetime, timezone

from dna.models import EvidenceStatus
from dna.transaction_feed import ESPNTransactionAdapter, TransactionFeedError

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)


def document(count=1):
    return json.dumps({
        "count": count,
        "transactions": [{
            "id": "tx-1",
            "date": "2026-12-18T18:30:00Z",
            "description": "Signed Example Player",
            "team": {"abbreviation": "BUF"},
            "type": "contract",
        }]
    })


class ESPNTransactionAdapterTests(unittest.TestCase):
    def adapter(self, body=None):
        calls = []
        instance = ESPNTransactionAdapter(
            transport=lambda url, timeout: calls.append((url, timeout)) or (body or document()),
            clock=lambda: NOW,
        )
        return instance, calls

    def test_normalizes_transaction_with_inferred_evidence(self):
        adapter, calls = self.adapter()
        result = adapter.fetch_transactions()
        self.assertEqual(len(calls), 1)
        self.assertIn("/transactions", calls[0][0])
        self.assertEqual(len(result.transactions), 1)
        tx = result.transactions[0]
        self.assertEqual(tx.record_id, "tx-1")
        self.assertEqual(tx.team, "BUF")
        self.assertEqual(tx.transaction_type, "contract")
        self.assertEqual(tx.occurred_at, datetime(2026, 12, 18, 18, 30, tzinfo=timezone.utc))
        self.assertEqual(tx.evidence.status, EvidenceStatus.INFERRED)
        self.assertTrue(result.complete)

    def test_partial_page_is_not_complete(self):
        adapter, _ = self.adapter(document(count=25))
        result = adapter.fetch_transactions()
        self.assertFalse(result.complete)
        self.assertEqual(result.reported_count, 25)

    def test_rejects_missing_transaction_array(self):
        adapter, _ = self.adapter(json.dumps({"count": 0}))
        with self.assertRaisesRegex(TransactionFeedError, "array"):
            adapter.fetch_transactions()

    def test_rejects_naive_transaction_timestamp_as_row_error(self):
        payload = json.loads(document())
        payload["transactions"][0]["date"] = "2026-12-18T18:30:00"
        adapter, _ = self.adapter(json.dumps(payload))
        result = adapter.fetch_transactions()
        self.assertEqual(result.transactions, ())
        self.assertFalse(result.complete)
        self.assertIn("timezone", result.rejected[0])

    def test_rejects_missing_team_abbreviation(self):
        payload = json.loads(document())
        payload["transactions"][0]["team"] = {"id": "2"}
        adapter, _ = self.adapter(json.dumps(payload))
        result = adapter.fetch_transactions()
        self.assertEqual(result.transactions, ())
        self.assertFalse(result.complete)
        self.assertIn("team.abbreviation", result.rejected[0])

    def test_deduplicates_repeated_ids(self):
        payload = json.loads(document(count=2))
        payload["transactions"].append(payload["transactions"][0])
        adapter, _ = self.adapter(json.dumps(payload))
        result = adapter.fetch_transactions()
        self.assertEqual(len(result.transactions), 1)
        self.assertEqual(result.duplicates_ignored, 1)
        self.assertTrue(result.complete)


if __name__ == "__main__":
    unittest.main()
