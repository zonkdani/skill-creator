#!/usr/bin/env python3
import json
import os
import subprocess
import sys
import tempfile
import unittest

import _helpers  # noqa: F401
from _helpers import SKILL_ROOT

SCRIPTS = os.path.join(SKILL_ROOT, "scripts")
EXAMPLES = os.path.join(SKILL_ROOT, "assets", "examples")


def run_script(name, *args):
    return subprocess.run([sys.executable, os.path.join(SCRIPTS, name), *args],
                          capture_output=True, text=True)


class TestEndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.hist = os.path.join(self.tmp, "hist")
        init = run_script("research_session.py", "init", "--history", self.hist,
                          "--budget-experiments", "50", "--seed", "123")
        self.assertEqual(init.returncode, 0, init.stderr)

    def test_run_example_experiments(self):
        for spec in sorted(os.listdir(EXAMPLES)):
            path = os.path.join(EXAMPLES, spec)
            r = run_script("run_experiment.py", path, "--history", self.hist)
            self.assertEqual(r.returncode, 0, f"{spec}: {r.stderr}")
            out = json.loads(r.stdout)
            self.assertEqual(out["status"], "success", spec)

    def test_reproducibility_same_seed(self):
        spec = os.path.join(EXAMPLES, "exp-monte-carlo-pi.json")
        r1 = run_script("run_experiment.py", spec, "--history", self.hist)
        r2 = run_script("run_experiment.py", spec, "--history", self.hist)
        e1 = json.loads(r1.stdout)["outcome"]["result"]["estimate"]
        e2 = json.loads(r2.stdout)["outcome"]["result"]["estimate"]
        self.assertEqual(e1, e2)

    def test_verify_history_all_pass(self):
        for spec in ("exp-monte-carlo-pi.json", "exp-rk4-exp-growth.json"):
            run_script("run_experiment.py", os.path.join(EXAMPLES, spec), "--history", self.hist)
        r = run_script("verify_results.py", "history", "--history", self.hist)
        out = json.loads(r.stdout)
        self.assertIsNotNone(out["result"]["all_pass"])
        self.assertTrue(out["result"]["all_pass"], out["result"])

    def test_report_generation(self):
        for spec in sorted(os.listdir(EXAMPLES)):
            run_script("run_experiment.py", os.path.join(EXAMPLES, spec), "--history", self.hist)
        out_md = os.path.join(self.tmp, "report.md")
        r = run_script("report.py", "--history", self.hist, "-o", out_md)
        self.assertEqual(r.returncode, 0, r.stderr)
        text = open(out_md, encoding="utf-8").read()
        for section in ("## Summary", "## Results", "## Verification status",
                        "## Reproducibility", "## Integrity statement"):
            self.assertIn(section, text)
        # no fabricated claim: every experiment name appears
        for spec in os.listdir(EXAMPLES):
            name = json.load(open(os.path.join(EXAMPLES, spec)))["name"]
            self.assertIn(name, text)

    def test_counterexample_example_falsifies(self):
        spec = os.path.join(EXAMPLES, "exp-counterexample-search.json")
        r = run_script("run_experiment.py", spec, "--history", self.hist)
        out = json.loads(r.stdout)
        self.assertTrue(out["outcome"]["result"]["found"])
        self.assertEqual(out["outcome"]["result"]["counterexample"], 3)

    def test_z3_example_valid(self):
        spec = os.path.join(EXAMPLES, "exp-z3-arithmetic.json")
        r = run_script("run_experiment.py", spec, "--history", self.hist)
        out = json.loads(r.stdout)
        self.assertIn(out["outcome"]["result"]["status"], ("valid", "not-executed"))


class TestLeanDegradation(unittest.TestCase):
    def test_lean_graceful_when_absent(self):
        r = run_script("lean_verify.py",
                       "--proof", "example : 1 + 1 = 2 := by rfl",
                       "--out", os.path.join(tempfile.mkdtemp(), "p.lean"))
        out = json.loads(r.stdout)
        self.assertIn(out["status"], ("proven", "not-executed", "failed"))
        if out["engine"] == "unavailable":
            self.assertEqual(out["status"], "not-executed")


if __name__ == "__main__":
    unittest.main()
