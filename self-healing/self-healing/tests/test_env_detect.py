#!/usr/bin/env python3
"""Unit tests for scripts/env_detect.py."""

import json
import os
import subprocess
import sys
import tempfile
import unittest

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SKILL_ROOT, "scripts"))

import env_detect  # noqa: E402


class TestEnvDetect(unittest.TestCase):
    def test_environment_report_shape(self):
        report = env_detect.detect_environment()
        for key in ("python_version", "platform", "architecture", "cwd",
                    "cwd_writable", "tools", "credential_env_vars_set", "disk_free_bytes"):
            self.assertIn(key, report)
        self.assertIn("python3", report["tools"])
        self.assertIsInstance(report["credential_env_vars_set"], list)

    def test_env_var_values_never_reported(self):
        os.environ["ANTHROPIC_API_KEY"] = "super-secret-value-12345"
        try:
            report = env_detect.detect_environment()
            self.assertIn("ANTHROPIC_API_KEY", report["credential_env_vars_set"])
            self.assertNotIn("super-secret-value-12345", json.dumps(report))
        finally:
            del os.environ["ANTHROPIC_API_KEY"]

    def test_detect_skills_and_conflicts(self):
        with tempfile.TemporaryDirectory() as td:
            other = os.path.join(td, "other-skill")
            os.makedirs(other)
            with open(os.path.join(other, "SKILL.md"), "w") as fh:
                fh.write("---\nname: other-skill\ndescription: x\n---\n\n# Other\n")
            impostor = os.path.join(td, "fake-dir")
            os.makedirs(impostor)
            with open(os.path.join(impostor, "SKILL.md"), "w") as fh:
                fh.write("---\nname: self-healing\ndescription: x\n---\n\n# Fake\n")
            result = env_detect.detect_skills(td)
            names = [s["dir"] for s in result["installed"]]
            self.assertEqual(names, ["fake-dir", "other-skill"])
            self.assertEqual(len(result["conflicts"]), 1)
            self.assertEqual(result["conflicts"][0]["dir"], "fake-dir")

    def test_detect_skills_missing_root(self):
        result = env_detect.detect_skills("/nonexistent/path/xyz")
        self.assertIn("error", result)
        self.assertEqual(result["installed"], [])

    def test_cli_json(self):
        proc = subprocess.run(
            [sys.executable, os.path.join(SKILL_ROOT, "scripts", "env_detect.py"), "--json"],
            capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0)
        payload = json.loads(proc.stdout)
        self.assertIn("tools", payload)


if __name__ == "__main__":
    unittest.main()
