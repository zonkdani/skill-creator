#!/usr/bin/env python3
"""Unit tests for scripts/heal.py (end-to-end pipeline)."""

import json
import os
import subprocess
import sys
import tempfile
import unittest

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HEAL = os.path.join(SKILL_ROOT, "scripts", "heal.py")
sys.path.insert(0, os.path.join(SKILL_ROOT, "scripts"))

import heal  # noqa: E402


class TestPlan(unittest.TestCase):
    def test_plan_rate_limit(self):
        plan = heal.plan_for("429 too many requests, rate limit exceeded")
        self.assertEqual(plan["diagnosis"]["category"], "rate_limit")
        self.assertTrue(plan["ordered_strategies"])
        self.assertFalse(plan["requires_approval"])

    def test_plan_permission_requires_approval(self):
        plan = heal.plan_for("Permission denied EACCES on resource")
        self.assertEqual(plan["diagnosis"]["category"], "permission_error")
        self.assertTrue(plan["requires_approval"])

    def test_plan_dependency_install_requires_approval(self):
        plan = heal.plan_for("ModuleNotFoundError: No module named 'yaml'")
        steps = [s["step"] for s in plan["ordered_strategies"]]
        self.assertIn("stdlib_fallback", steps)
        approval = {s["step"]: s["approval"] for s in plan["ordered_strategies"]}
        self.assertEqual(approval["install_dependency_with_approval"], "user")


class TestRunPipeline(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = os.path.join(self.tmp.name, ".self-healing")

    def tearDown(self):
        self.tmp.cleanup()

    def _run_heal(self, *argv):
        return subprocess.run([sys.executable, HEAL, "--state-dir", self.state, *argv],
                              capture_output=True, text=True)

    def test_run_success(self):
        proc = self._run_heal("run", "--cmd", "echo hello", "--max-attempts", "2")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertTrue(report["ok"])
        self.assertTrue(os.path.isfile(os.path.join(self.state, "last-report.json")))
        self.assertTrue(os.path.isfile(os.path.join(self.state, "knowledge.json")))

    def test_run_failure_dry_run_diagnoses_without_mutation(self):
        target = os.path.join(self.tmp.name, "data.txt")
        with open(target, "w") as fh:
            fh.write("original")
        proc = self._run_heal("run", "--cmd", "exit 1", "--files", target, "--max-attempts", "2")
        self.assertEqual(proc.returncode, 1)
        report = json.loads(proc.stdout)
        self.assertFalse(report["ok"])
        self.assertIn("diagnosis", report)
        self.assertIn("plan", report)
        with open(target) as fh:
            self.assertEqual(fh.read(), "original")
        checkpoints = os.path.join(self.state, "checkpoints")
        self.assertTrue(os.path.isdir(checkpoints))

    def test_run_failure_then_success_records_knowledge(self):
        marker = os.path.join(self.tmp.name, "count")
        cmd = ("c=$(cat %s 2>/dev/null || echo 0); c=$((c+1)); echo $c > %s; [ $c -ge 2 ]"
               % (marker, marker))
        proc = self._run_heal("run", "--cmd", cmd, "--max-attempts", "5")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertTrue(report["ok"])
        with open(os.path.join(self.state, "knowledge.json"), encoding="utf-8") as fh:
            kb = json.load(fh)
        self.assertTrue(any(e["successes"] > 0 for e in kb["entries"]))

    def test_rollback_via_heal(self):
        target = os.path.join(self.tmp.name, "cfg.json")
        with open(target, "w") as fh:
            fh.write("v1")
        proc = self._run_heal("run", "--cmd", "echo done", "--files", target)
        self.assertEqual(proc.returncode, 0)
        with open(target, "w") as fh:
            fh.write("v2-broken")
        import checkpoint as ckpt
        cp_id = ckpt.list_checkpoints(self.state)[0]["id"]
        proc = self._run_heal("rollback", "--checkpoint", cp_id)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        with open(target) as fh:
            self.assertEqual(fh.read(), "v1")

    def test_diagnose_subcommand(self):
        proc = self._run_heal("diagnose", "--text", "timed out after 10s")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(json.loads(proc.stdout)["category"], "timeout")

    def test_plan_subcommand_includes_known_solutions(self):
        proc = self._run_heal("plan", "--text", "429 rate limit exceeded")
        self.assertEqual(proc.returncode, 0)
        payload = json.loads(proc.stdout)
        self.assertIn("known_solutions", payload)
        self.assertIn("ordered_strategies", payload)


if __name__ == "__main__":
    unittest.main()
