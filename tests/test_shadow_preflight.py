import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "run_shadow_preflight.py"


class ShadowPreflightOfflineTests(unittest.TestCase):
    def test_missing_yahoo_token_exits_safely_without_network_or_league_claims(self):
        env = os.environ.copy()
        env.pop("YAHOO_ACCESS_TOKEN", None)
        with tempfile.TemporaryDirectory() as working_dir:
            result = subprocess.run(
                [sys.executable, str(SCRIPT)],
                cwd=working_dir,
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(
                "SHADOW_PREFLIGHT_SKIPPED reason=YAHOO_ACCESS_TOKEN_not_configured",
                result.stdout,
            )
            report_path = Path(working_dir) / "shadow_preflight_report.json"
            self.assertTrue(report_path.exists())
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertFalse(report["ready"])
            self.assertTrue(report["shadow_only"])
            self.assertEqual(report["provider_write_actions"], 0)
            self.assertEqual(report["leagues"], [])
            self.assertEqual(
                report["reason"], "YAHOO_ACCESS_TOKEN_not_configured"
            )


if __name__ == "__main__":
    unittest.main()
