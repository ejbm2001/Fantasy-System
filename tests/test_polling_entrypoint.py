"""The protected live runner must refuse to poll without all gates."""
import contextlib
import io
import os
import unittest
from unittest.mock import patch

from scripts.run_nfl_refresh import main


class PollingEntrypointTests(unittest.TestCase):
    def test_missing_live_acceptance_gate_blocks_polling(self):
        env = {
            "SPORTSDATAIO_API_KEY": "secret-value",
            "SPORTSDATAIO_NFL_FEEDS_ENABLED": "true",
            "SPORTSDATAIO_NFL_FEEDS_CONFIGURED": "true",
        }
        output = io.StringIO()
        with patch.dict(os.environ, env, clear=True), contextlib.redirect_stdout(output):
            self.assertEqual(main(), 0)
        self.assertIn("SPORTSDATAIO_LIVE_POLL_ACCEPTED=true", output.getvalue())
        self.assertNotIn("secret-value", output.getvalue())

    def test_missing_secret_blocks_polling(self):
        env = {
            "SPORTSDATAIO_NFL_FEEDS_ENABLED": "true",
            "SPORTSDATAIO_NFL_FEEDS_CONFIGURED": "true",
            "SPORTSDATAIO_LIVE_POLL_ACCEPTED": "true",
        }
        output = io.StringIO()
        with patch.dict(os.environ, env, clear=True), contextlib.redirect_stdout(output):
            self.assertEqual(main(), 0)
        self.assertIn("SPORTSDATAIO_API_KEY", output.getvalue())


if __name__ == "__main__":
    unittest.main()
