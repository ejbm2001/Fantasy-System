"""Tests for the configurable HTTPS JSON NFL adapter."""

import json
import unittest
from datetime import datetime, timezone

from dna.http_adapter import JsonFeedConfig, JsonRestNFLAdapter
from dna.models import EventKind, EvidenceStatus


class HttpAdapterTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 15, 20, 0, tzinfo=timezone.utc)
        self.config = JsonFeedConfig(
            source_name="fixture-feed",
            endpoint_url="https://provider.example/api/injuries",
            records_path=("data", "items"),
            source_record_id_path=("id",),
            player_name_path=("player", "name"),
            team_path=("team", "abbr"),
            occurred_at_path=("updated_at",),
            statement_path=("description",),
            source_url_path=("url",),
            event_kind=EventKind.INJURY,
            auth_header="X-API-Key",
            since_query_parameter="since",
        )
        self.document = {
            "data": {
                "items": [{
                    "id": "inj-123",
                    "player": {"name": "Example RB"},
                    "team": {"abbr": "NE"},
                    "updated_at": "2026-12-15T19:00:00Z",
                    "description": "Player listed questionable.",
                    "url": "https://provider.example/injury/123",
                }]
            }
        }

    def test_maps_json_and_keeps_secret_in_header(self):
        calls = []
        def transport(url, headers, timeout):
            calls.append((url, headers, timeout))
            return json.dumps(self.document).encode()

        adapter = JsonRestNFLAdapter(
            self.config, secret="secret-value", transport=transport,
            clock=lambda: self.now,
        )
        result = adapter.fetch_updates()
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].player_name, "Example RB")
        self.assertEqual(result[0].team, "NE")
        self.assertEqual(result[0].source_url, "https://provider.example/injury/123")
        self.assertEqual(calls[0][1]["X-API-Key"], "secret-value")
        self.assertNotIn("secret-value", calls[0][0])

    def test_since_parameter_is_added_and_timezone_normalized(self):
        calls = []
        adapter = JsonRestNFLAdapter(
            self.config, secret="x",
            transport=lambda url, headers, timeout: (
                calls.append(url) or json.dumps(self.document).encode()
            ),
            clock=lambda: self.now,
        )
        adapter.fetch_updates(since=datetime(2026, 12, 15, 18, 0, tzinfo=timezone.utc))
        self.assertIn("since=2026-12-15T18%3A00%3A00%2B00%3A00", calls[0])

    def test_auth_secret_required_when_header_configured(self):
        with self.assertRaisesRegex(ValueError, "runtime secret"):
            JsonRestNFLAdapter(self.config)

    def test_non_https_endpoint_rejected(self):
        with self.assertRaisesRegex(ValueError, "HTTPS"):
            JsonFeedConfig(
                source_name="bad", endpoint_url="http://unsafe.example",
                records_path=("items",), source_record_id_path=("id",),
                player_name_path=("name",), team_path=("team",),
                occurred_at_path=("at",), statement_path=("note",),
                event_kind=EventKind.TRANSACTION,
            )

    def test_missing_required_field_fails_closed(self):
        bad = {"data": {"items": [{"id": "x"}]}}
        adapter = JsonRestNFLAdapter(
            self.config, secret="x",
            transport=lambda url, headers, timeout: json.dumps(bad).encode(),
            clock=lambda: self.now,
        )
        with self.assertRaisesRegex(ValueError, "invalid provider record"):
            adapter.fetch_updates()

    def test_timezone_missing_from_provider_timestamp_rejected(self):
        bad = json.loads(json.dumps(self.document))
        bad["data"]["items"][0]["updated_at"] = "2026-12-15T19:00:00"
        adapter = JsonRestNFLAdapter(
            self.config, secret="x",
            transport=lambda url, headers, timeout: json.dumps(bad).encode(),
            clock=lambda: self.now,
        )
        with self.assertRaisesRegex(ValueError, "timezone"):
            adapter.fetch_updates()

    def test_invalid_json_rejected(self):
        adapter = JsonRestNFLAdapter(
            self.config, secret="x",
            transport=lambda url, headers, timeout: b"not-json",
            clock=lambda: self.now,
        )
        with self.assertRaisesRegex(ValueError, "invalid JSON"):
            adapter.fetch_updates()


if __name__ == "__main__":
    unittest.main()
