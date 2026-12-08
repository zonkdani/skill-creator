#!/usr/bin/env python3
"""Unit tests for scripts/validate_repair.py."""

import os
import sys
import unittest

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SKILL_ROOT, "scripts"))

import validate_repair  # noqa: E402


class TestValidateRepair(unittest.TestCase):
    def test_all_pass(self):
        report = validate_repair.validate("echo ok", ["echo a", "echo b"])
        self.assertTrue(report["ok"])
        self.assertEqual(report["passed"], 3)
        self.assertEqual(report["total"], 3)

    def test_target_failure(self):
        report = validate_repair.validate("exit 1", [])
        self.assertFalse(report["ok"])
        self.assertEqual(report["results"][0]["kind"], "target")
        self.assertFalse(report["results"][0]["ok"])

    def test_regression_failure_detected(self):
        report = validate_repair.validate("echo ok", ["exit 2"])
        self.assertFalse(report["ok"])
        self.assertEqual(report["passed"], 1)
        self.assertEqual(report["total"], 2)

    def test_timeout_is_failure_not_crash(self):
        report = validate_repair.validate("python3 -c \"import time; time.sleep(5)\"", [], timeout=0.5)
        self.assertFalse(report["ok"])
        self.assertIn("timed out", report["results"][0]["stderr"])

    def test_empty_report_not_ok(self):
        report = validate_repair.validate(None, [])
        self.assertFalse(report["ok"])
        self.assertEqual(report["total"], 0)


if __name__ == "__main__":
    unittest.main()
