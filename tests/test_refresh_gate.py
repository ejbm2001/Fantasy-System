"""Tests for fail-closed scheduled refresh configuration gating."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from scripts.check_nfl_refresh_gate import main


def reviewed_contract():
    feeds = []
    for name, kind, endpoint in (
        ("injuries", "injury", "Injuries/2026REG/16"),
        ("depth_charts", "role_change", "DepthChartsAll"),
        ("transactions", "transaction", "TransactionsByDate/2026-12-15"),
    ):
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


class RefreshGateTests(unittest.TestCase):
    def test_missing_secret_skips_safely(self):
        env = {"SPORTSDATAIO_NFL_FEEDS_ENABLED": "true", "SPORTSDATAIO_NFL_FEEDS_CONFIGURED": "true"}
        output = io.StringIO()
        with patch.dict(os.environ, env, clear=True), contextlib.redirect_stdout(output):
            self.assertEqual(main(), 0)
        self.assertIn("safely skipped", output.getvalue())

    def test_disabled_variable_skips_safely(self):
        env = {"SPORTSDATAIO_API_KEY": "secret-value", "SPORTSDATAIO_NFL_FEEDS_CONFIGURED": "true"}
        output = io.StringIO()
        with patch.dict(os.environ, env, clear=True), contextlib.redirect_stdout(output):
            self.assertEqual(main(), 0)
        self.assertIn("SPORTSDATAIO_NFL_FEEDS_ENABLED=true", output.getvalue())
        self.assertNotIn("secret-value", output.getvalue())

    def test_disabled_checked_in_template_fails_closed(self):
        env = {"SPORTSDATAIO_API_KEY": "secret-value", "SPORTSDATAIO_NFL_FEEDS_ENABLED": "true",
               "SPORTSDATAIO_NFL_FEEDS_CONFIGURED": "true"}
        output = io.StringIO()
        with patch.dict(os.environ, env, clear=True), contextlib.redirect_stdout(output):
            self.assertEqual(main(), 0)
        self.assertIn("feed contract invalid", output.getvalue())
        self.assertNotIn("secret-value", output.getvalue())

    def test_valid_contract_still_does_not_claim_live_runner_ready(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json") as contract:
            json.dump(reviewed_contract(), contract)
            contract.flush()
            env = {
                "SPORTSDATAIO_API_KEY": "secret-value",
                "SPORTSDATAIO_NFL_FEEDS_ENABLED": "true",
                "SPORTSDATAIO_NFL_FEEDS_CONFIGURED": "true",
                "SPORTSDATAIO_NFL_FEEDS_CONFIG": contract.name,
            }
            output = io.StringIO()
            with patch.dict(os.environ, env, clear=True), contextlib.redirect_stdout(output):
                self.assertEqual(main(), 0)
            self.assertIn("feed contract validated (3 feeds)", output.getvalue())
            self.assertIn("live polling remains blocked", output.getvalue())
            self.assertNotIn("secret-value", output.getvalue())


if __name__ == "__main__":
    unittest.main()
