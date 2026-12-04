"""Real loopback HTTP subprocess smoke test, not an autonomous-model test."""
import json
from pathlib import Path
import subprocess
import sys
import unittest


class LiveServiceProbeTests(unittest.TestCase):
    def test_scripted_config_repair_changes_real_http_response(self):
        script = Path(__file__).resolve().parents[1] / "scripts" / "probe_live_service.py"
        completed = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(script)],
            capture_output=True, encoding="utf-8", timeout=60,
        )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        result = json.loads(completed.stdout)
        self.assertEqual(result["broken"]["status"], 503)
        self.assertEqual(result["repaired"]["status"], 200)
        self.assertEqual(result["restart_durability"]["status"], 200)
        self.assertTrue(result["backup_preserved"])
        self.assertTrue(result["passed"])
        self.assertTrue(result["scripted_not_model"])
        self.assertFalse(result["docker_isolation_tested"])


if __name__ == "__main__":
    unittest.main()
