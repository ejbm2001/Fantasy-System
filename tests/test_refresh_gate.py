"""Tests for fail-closed scheduled refresh configuration gating."""
import contextlib
import io
import os
import unittest
from unittest.mock import patch

from scripts.check_nfl_refresh_gate import main


class RefreshGateTests(unittest.TestCase):
    def test_missing_secret_skips_safely(self):
        env = {"SPORTSDATAIO_NFL_FEEDS_ENABLED": "true", "SPORTSDATAIO_NFL_FEEDS_CONFIGURED": "true"}
        output = io.StringIO()
        with patch.dict(os.environ, env, clear=True), contextlib.redirect_stdout(output):
            self.assertEqual(main(), 0)
        self.assertIn("safely skipped", output.getvalue())
        self.assertNotIn("secret-value", output.getvalue())

    def test_disabled_variable_skips_safely(self):
        env = {"SPORTSDATAIO_API_KEY": "secret-value", "SPORTSDATAIO_NFL_FEEDS_CONFIGURED": "true"}
        output = io.StringIO()
        with patch.dict(os.environ, env, clear=True), contextlib.redirect_stdout(output):
            self.assertEqual(main(), 0)
        self.assertIn("SPORTSDATAIO_NFL_FEEDS_ENABLED=true", output.getvalue())
        self.assertNotIn("secret-value", output.getvalue())

    def test_all_gates_do_not_claim_live_polling_is_ready(self):
        env = {"SPORTSDATAIO_API_KEY": "secret-value", "SPORTSDATAIO_NFL_FEEDS_ENABLED": "true",
               "SPORTSDATAIO_NFL_FEEDS_CONFIGURED": "true"}
        output = io.StringIO()
        with patch.dict(os.environ, env, clear=True), contextlib.redirect_stdout(output):
            self.assertEqual(main(), 0)
        self.assertIn("live endpoint mappings", output.getvalue())
        self.assertNotIn("secret-value", output.getvalue())


if __name__ == "__main__":
    unittest.main()