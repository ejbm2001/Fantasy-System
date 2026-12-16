"""Tests for fail-closed SportsDataIO contract validation."""
import copy
import unittest

from dna.feed_contract import validate_feed_contract_document


def valid_contract():
    names = {
        "injuries": ("injury", "Injuries"),
        "depth_charts": ("role_change", "DepthChartsAll"),
        "transactions": ("transaction", "TransactionsByDate/2026-12-15"),
    }
    feeds = []
    for name, (kind, endpoint) in names.items():
        feeds.append({
            "name": name,
            "endpoint_url": f"https://api.sportsdata.io/v3/nfl/scores/json/{endpoint}",
            "event_kind": kind,
            "mapping": {
                "records": ["items"], "record_id": ["id"],
                "player_name": ["player"], "team": ["team"],
                "occurred_at": ["updated"], "statement": ["note"],
            },
        })
    return {
        "contract_version": 1, "provider": "sportsdataio",
        "licensed_access_confirmed": True, "schema_reviewed": True,
        "feeds": feeds,
    }


class FeedContractTests(unittest.TestCase):
    def test_valid_complete_contract(self):
        result = validate_feed_contract_document(valid_contract())
        self.assertEqual({item.name for item in result}, {"injuries", "depth_charts", "transactions"})
        self.assertEqual(result[0].config.auth_header, "Ocp-Apim-Subscription-Key")

    def test_license_and_schema_review_are_mandatory(self):
        for key in ("licensed_access_confirmed", "schema_reviewed"):
            doc = valid_contract()
            doc[key] = False
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "must be true"):
                validate_feed_contract_document(doc)

    def test_rejects_untrusted_host_and_host_suffix_spoof(self):
        for host in ("https://evil.example/v3/nfl/feed", "https://api.sportsdata.io.evil.example/v3/nfl/feed"):
            doc = valid_contract()
            doc["feeds"][0]["endpoint_url"] = host
            with self.subTest(host=host), self.assertRaisesRegex(ValueError, "SportsDataIO NFL URL"):
                validate_feed_contract_document(doc)

    def test_rejects_credentials_query_and_nonstandard_port(self):
        for url in (
            "https://user:pass@api.sportsdata.io/v3/nfl/feed",
            "https://api.sportsdata.io:444/v3/nfl/feed",
            "https://api.sportsdata.io/v3/nfl/feed?key=secret",
        ):
            doc = valid_contract()
            doc["feeds"][0]["endpoint_url"] = url
            with self.subTest(url=url), self.assertRaises(ValueError):
                validate_feed_contract_document(doc)

    def test_rejects_missing_feed_or_duplicate_feed(self):
        doc = valid_contract()
        doc["feeds"].pop()
        with self.assertRaisesRegex(ValueError, "missing"):
            validate_feed_contract_document(doc)
        doc = valid_contract()
        doc["feeds"][1]["name"] = "injuries"
        with self.assertRaisesRegex(ValueError, "duplicate"):
            validate_feed_contract_document(doc)

    def test_rejects_unknown_or_missing_mapping_fields(self):
        doc = valid_contract()
        doc["feeds"][0]["mapping"]["mystery"] = ["field"]
        with self.assertRaisesRegex(ValueError, "unknown keys"):
            validate_feed_contract_document(doc)
        doc = valid_contract()
        del doc["feeds"][0]["mapping"]["team"]
        with self.assertRaisesRegex(ValueError, "missing"):
            validate_feed_contract_document(doc)

    def test_rejects_unknown_feed_contract_keys(self):
        doc = valid_contract()
        doc["feeds"][0]["since_paramter"] = "updatedSince"
        with self.assertRaisesRegex(ValueError, "unknown keys"):
            validate_feed_contract_document(doc)

    def test_accepts_documented_incremental_cursor_parameter(self):
        doc = valid_contract()
        doc["feeds"][0]["since_query_parameter"] = "updatedSince"
        validated = validate_feed_contract_document(doc)
        injury = next(item for item in validated if item.name == "injuries")
        self.assertEqual(injury.config.since_query_parameter, "updatedSince")

    def test_rejects_unsafe_incremental_cursor_parameter(self):
        for value in ("updatedSince&apiKey=secret", "../since", "", 12):
            doc = valid_contract()
            doc["feeds"][0]["since_query_parameter"] = value
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "simple documented"):
                validate_feed_contract_document(doc)

    def test_rejects_empty_or_non_string_mapping_path(self):
        for value in ([], ["player", 4], "player"):
            doc = valid_contract()
            doc["feeds"][0]["mapping"]["player_name"] = value
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "field-name strings"):
                validate_feed_contract_document(doc)


if __name__ == "__main__":
    unittest.main()
