#!/usr/bin/env python3
"""Unit tests for scripts/diagnose.py."""

import json
import os
import subprocess
import sys
import unittest

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SKILL_ROOT, "scripts"))

import diagnose  # noqa: E402


class TestDiagnose(unittest.TestCase):
    def test_rate_limit(self):
        d = diagnose.diagnose("Error 429: rate limit exceeded, too many requests")
        self.assertEqual(d["category"], "rate_limit")
        self.assertTrue(d["retryable"])
        self.assertIn("backoff_retry", d["strategies"])

    def test_timeout(self):
        d = diagnose.diagnose("requests.exceptions.ReadTimeout: timed out after 30s")
        self.assertEqual(d["category"], "timeout")
        self.assertTrue(d["retryable"])

    def test_network(self):
        d = diagnose.diagnose("ECONNREFUSED 127.0.0.1:443 connection refused")
        self.assertEqual(d["category"], "network_error")

    def test_permission(self):
        d = diagnose.diagnose("Permission denied: '/etc/shadow' EACCES")
        self.assertEqual(d["category"], "permission_error")
        self.assertFalse(d["retryable"])

    def test_dependency(self):
        d = diagnose.diagnose("ModuleNotFoundError: No module named 'requests'")
        self.assertEqual(d["category"], "dependency_error")
        d2 = diagnose.diagnose("bash: foo: command not found")
        self.assertEqual(d2["category"], "dependency_error")

    def test_config(self):
        d = diagnose.diagnose("JSONDecodeError: Expecting ',' delimiter in config.json")
        self.assertEqual(d["category"], "config_error")

    def test_api_error(self):
        d = diagnose.diagnose("HTTP 401 Unauthorized: invalid api key")
        self.assertEqual(d["category"], "api_error")
        self.assertFalse(d["retryable"])

    def test_script_error(self):
        d = diagnose.diagnose("Traceback ... ValueError: bad input\nexit code 1")
        self.assertEqual(d["category"], "script_error")

    def test_unknown_fallback(self):
        d = diagnose.diagnose("something completely unexpected happened")
        self.assertEqual(d["category"], "unknown")
        self.assertEqual(d["confidence"], "low")

    def test_confidence_levels(self):
        self.assertEqual(diagnose.diagnose("429 too many requests").get("confidence"), "high")
        self.assertEqual(diagnose.diagnose("request deadline exceeded").get("confidence"), "medium")

    def test_signature_stable_across_numbers_and_paths(self):
        a = diagnose.diagnose("timeout after 30s on /home/u/a/file.py")
        b = diagnose.diagnose("timeout after 99s on /home/u/b/other.py")
        self.assertEqual(a["signature"], b["signature"])

    def test_signature_differs_for_different_errors(self):
        a = diagnose.diagnose("timeout after 30s")
        b = diagnose.diagnose("429 rate limit exceeded")
        self.assertNotEqual(a["signature"], b["signature"])

    def test_empty_text(self):
        d = diagnose.diagnose("")
        self.assertEqual(d["category"], "unknown")

    def test_cli_json(self):
        proc = subprocess.run(
            [sys.executable, os.path.join(SKILL_ROOT, "scripts", "diagnose.py"),
             "--text", "429 too many requests", "--json"],
            capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["category"], "rate_limit")

    def test_cli_no_input(self):
        proc = subprocess.run(
            [sys.executable, os.path.join(SKILL_ROOT, "scripts", "diagnose.py"), "--text", ""],
            capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()
