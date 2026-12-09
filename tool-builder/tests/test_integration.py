#!/usr/bin/env python3
"""End-to-end integration tests: generate a tool, run it against the loopback
mock API through test_tool.py, and verify structured JSON output."""

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
EXAMPLES = os.path.join(HERE, "..", "assets", "examples")


class TestEndToEnd(unittest.TestCase):
    def test_generate_then_test_against_mock_api(self):
        with tempfile.TemporaryDirectory() as out:
            gen = subprocess.run(
                [sys.executable, os.path.join(SCRIPTS, "generate_tool.py"),
                 "--spec", os.path.join(EXAMPLES, "weather_lookup_spec.json"),
                 "--output", os.path.join(out, "tools")],
                capture_output=True, text=True, timeout=30)
            self.assertEqual(gen.returncode, 0, gen.stderr)
            tool = json.loads(gen.stdout)["path"]

            env = dict(os.environ, TOOL_BUILDER_TEST_INPUT='{"city": "Paris"}')
            proc = subprocess.run(
                [sys.executable, os.path.join(SCRIPTS, "test_tool.py"), tool, "--mock"],
                capture_output=True, text=True, timeout=120, env=env)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            report = json.loads(proc.stdout)
            self.assertTrue(report["ok"], json.dumps(report, indent=2))
            self.assertEqual(report["summary"]["unit"], 4)
            self.assertGreaterEqual(report["summary"]["integration"], 2)

    def test_env_detection(self):
        proc = subprocess.run(
            [sys.executable, os.path.join(SCRIPTS, "check_env.py"), "--json"],
            capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0)
        report = json.loads(proc.stdout)
        self.assertIn("python", report["supported_tool_languages"])
        self.assertIn("python_version", report)


if __name__ == "__main__":
    unittest.main()
