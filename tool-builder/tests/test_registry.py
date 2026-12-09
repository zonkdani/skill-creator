#!/usr/bin/env python3
"""Tests for the persistent tool registry (register, update, rollback)."""

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
EXAMPLES = os.path.join(HERE, "..", "assets", "examples")


def cli(registry, backup_dir, *args):
    return subprocess.run(
        [sys.executable, os.path.join(SCRIPTS, "registry.py"),
         "--registry", registry, "--backup-dir", backup_dir] + list(args),
        capture_output=True, text=True, timeout=30,
    )


class TestRegistry(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.registry = os.path.join(self.tmp.name, "registry.json")
        self.backup_dir = os.path.join(self.tmp.name, "backups")
        self.spec = os.path.join(EXAMPLES, "weather_lookup_spec.json")
        gen = subprocess.run(
            [sys.executable, os.path.join(SCRIPTS, "generate_tool.py"), "--spec", self.spec,
             "--output", os.path.join(self.tmp.name, "tools")],
            capture_output=True, text=True, timeout=30)
        self.assertEqual(gen.returncode, 0, gen.stderr)
        self.tool = json.loads(gen.stdout)["path"]

    def tearDown(self):
        self.tmp.cleanup()

    def test_register_list_show(self):
        proc = cli(self.registry, self.backup_dir, "register", self.tool, "--spec", self.spec)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual(report["version"], 1)
        self.assertTrue(os.path.isdir(report and os.path.join(self.backup_dir, "weather-lookup", "v1")))
        proc = cli(self.registry, self.backup_dir, "list")
        self.assertIn("weather-lookup  v1", proc.stdout)
        proc = cli(self.registry, self.backup_dir, "show", "weather-lookup")
        entry = json.loads(proc.stdout)
        self.assertEqual(len(entry["versions"]), 1)
        self.assertEqual(len(entry["versions"][0]["sha256"]), 64)

    def test_update_and_rollback(self):
        cli(self.registry, self.backup_dir, "register", self.tool, "--spec", self.spec)
        with open(self.tool, "a", encoding="utf-8") as fh:
            fh.write("\n# v2 change\n")
        proc = cli(self.registry, self.backup_dir, "update", self.tool, "--spec", self.spec)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["version"], 2)
        proc = cli(self.registry, self.backup_dir, "show", "weather-lookup")
        self.assertEqual(len(json.loads(proc.stdout)["versions"]), 2)
        proc = cli(self.registry, self.backup_dir, "rollback", "weather-lookup")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["rolled_back_to"], 1)
        with open(self.tool, encoding="utf-8") as fh:
            self.assertNotIn("# v2 change", fh.read())

    def test_rollback_unknown_tool_fails(self):
        proc = cli(self.registry, self.backup_dir, "rollback", "nope")
        self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()
