#!/usr/bin/env python3
"""Offline tests for the test-driven-development skill."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

import test_planner as tp  # noqa: E402
import test_integrity as ti  # noqa: E402
import result_analyzer as ra  # noqa: E402
import tdd_workflow as tw  # noqa: E402

BUGGY_PRICING = (
    "def calculate_total(prices, discount_percent=0):\n"
    "    subtotal = sum(prices)\n"
    "    return subtotal - discount_percent\n"
)

FIXED_PRICING = (
    "def calculate_total(prices, discount_percent=0):\n"
    "    subtotal = sum(prices)\n"
    "    return subtotal * (1 - discount_percent / 100)\n"
)

TEST_PRICING = (
    "import unittest\n"
    "import sys, os\n"
    "sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))\n"
    "from pricing import calculate_total\n"
    "\n"
    "class TestPricing(unittest.TestCase):\n"
    "    def test_ten_percent(self):\n"
    "        self.assertAlmostEqual(calculate_total([200], 10), 180.0)\n"
    "    def test_no_discount(self):\n"
    "        self.assertEqual(calculate_total([50, 50]), 100)\n"
    "    def test_empty(self):\n"
    "        self.assertEqual(calculate_total([]), 0)\n"
)


def make_project(root: Path, pricing_src: str) -> Path:
    (root / "pricing.py").write_text(pricing_src, encoding="utf-8")
    tdir = root / "tests"
    tdir.mkdir(exist_ok=True)
    (tdir / "test_pricing.py").write_text(TEST_PRICING, encoding="utf-8")
    return root


class TestPlanner(unittest.TestCase):
    def test_plan_functions_and_boundary(self):
        plan = tp.plan_for_source(BUGGY_PRICING, "pricing.py")
        self.assertEqual(len(plan["functions"]), 1)
        fn = plan["functions"][0]
        self.assertEqual(fn["name"], "calculate_total")
        kinds = {c["kind"] for c in fn["cases"]}
        self.assertIn("boundary", kinds)
        self.assertIn("normal", kinds)
        # discount_percent has a default -> default case
        self.assertTrue(any(c["kind"] == "default" for c in fn["cases"]))

    def test_plan_class_methods(self):
        src = "class Cart:\n    def add(self, item, qty=1):\n        pass\n"
        plan = tp.plan_for_source(src)
        self.assertEqual(plan["classes"][0]["name"], "Cart")
        self.assertEqual(plan["classes"][0]["methods"][0]["name"], "add")

    def test_plan_syntax_error(self):
        plan = tp.plan_for_source("def broken(:\n")
        self.assertIn("error", plan)

    def test_suggest_test_filename(self):
        self.assertEqual(tp.suggest_test_filename("shop/pricing.py"), "test_pricing.py")
        self.assertEqual(tp.suggest_test_filename("shop/__init__.py"), "test_shop.py")


class TestIntegrity(unittest.TestCase):
    def test_hash_stable(self):
        self.assertEqual(ti.sha256_text("abc"), ti.sha256_text("abc"))
        self.assertNotEqual(ti.sha256_text("a"), ti.sha256_text("b"))

    def test_snapshot_and_compare(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            make_project(root, BUGGY_PRICING)
            snap = ti.snapshot_test_files(root)
            self.assertIn("tests/test_pricing.py", snap)
            # unchanged -> integrity ok
            result = ti.compare_snapshots(snap, snap)
            self.assertTrue(result["integrity_ok"])
            self.assertEqual(result["changed"], [])
            # modify test file -> changed detected
            f = root / "tests" / "test_pricing.py"
            f.write_text(f.read_text(encoding="utf-8") + "\n# x\n", encoding="utf-8")
            snap2 = ti.snapshot_test_files(root)
            result2 = ti.compare_snapshots(snap, snap2)
            self.assertIn("tests/test_pricing.py", result2["changed"])

    def test_detect_skipped(self):
        src = (
            "import unittest\n"
            "class T(unittest.TestCase):\n"
            "    @unittest.skip('reason')\n"
            "    def test_a(self): pass\n"
            "    def test_b(self): self.skipTest('x')\n"
        )
        r = ti.detect_skipped_tests(src)
        self.assertEqual(r["skip_decorators"], 1)
        self.assertEqual(r["explicit_skips"], 1)

    def test_detect_weakened_assertions(self):
        old = "self.assertEqual(f(1), 2)\nself.assertEqual(f(2), 3)\n"
        new = "self.assertTrue(f(1))\n"
        r = ti.detect_weakened_assertions(old, new)
        self.assertTrue(r["weakened"])
        self.assertTrue(any(f["type"] == "fewer_assertions" for f in r["findings"]))
        self.assertTrue(any(f["type"] == "downgraded_or_removed_assert" for f in r["findings"]))

    def test_not_weakened_when_strong(self):
        old = "self.assertEqual(f(1), 2)\n"
        new = "self.assertEqual(f(1), 2)\nself.assertEqual(f(2), 3)\n"
        r = ti.detect_weakened_assertions(old, new)
        self.assertFalse(r["weakened"])

    def test_detect_missing_tests(self):
        with tempfile.TemporaryDirectory() as td:
            root = make_project(Path(td), BUGGY_PRICING)
            r = ti.detect_missing_tests(root, "pricing")
            self.assertFalse(r["missing"])
            r2 = ti.detect_missing_tests(root, "nonexistent_module")
            self.assertTrue(r2["missing"])


class TestResultAnalyzer(unittest.TestCase):
    def test_run_failing_suite(self):
        with tempfile.TemporaryDirectory() as td:
            root = make_project(Path(td), BUGGY_PRICING)
            a = ra.run_unittest(root / "tests", root=root)
            self.assertGreater(a["tests_run"], 0)
            self.assertGreater(a["failures"] + a["errors"], 0)
            self.assertFalse(a["success"])

    def test_run_passing_suite(self):
        with tempfile.TemporaryDirectory() as td:
            root = make_project(Path(td), FIXED_PRICING)
            a = ra.run_unittest(root / "tests", root=root)
            self.assertTrue(a["success"])
            self.assertEqual(a["failures"], 0)
            self.assertGreater(a["tests_run"], 0)

    def test_zero_tests_never_success(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "tests").mkdir()
            (root / "tests" / "test_empty.py").write_text(
                "import unittest\nclass T(unittest.TestCase):\n    pass\n", encoding="utf-8")
            a = ra.run_unittest(root / "tests", root=root)
            v = ra.analyze_result(a)
            self.assertEqual(v["verdict"], "fail")
            self.assertTrue(a["zero_tests"])
            self.assertFalse(a["success"])


class TestTddWorkflow(unittest.TestCase):
    def test_red_then_green_then_refactor(self):
        with tempfile.TemporaryDirectory() as td:
            root = make_project(Path(td), BUGGY_PRICING)
            red = tw.phase_red(root / "tests", root=root)
            self.assertTrue(red["met"])
            self.assertFalse(red["analysis"]["success"])
            # fix the bug
            (root / "pricing.py").write_text(FIXED_PRICING, encoding="utf-8")
            green = tw.phase_green(root / "tests", root=root)
            self.assertTrue(green["met"])
            self.assertTrue(green["analysis"]["success"])
            refactor = tw.phase_refactor(root / "tests", root=root, baseline=green["analysis"])
            self.assertTrue(refactor["met"])
            self.assertTrue(refactor["behavior_preserved"])

    def test_full_cycle_report(self):
        with tempfile.TemporaryDirectory() as td:
            root = make_project(Path(td), FIXED_PRICING)
            cyc = tw.full_cycle(root / "tests", root=root)
            self.assertIn("phases", cyc)
            self.assertTrue(cyc["green_met"])
            self.assertTrue(cyc["refactor_met"])

    def test_verify_no_zero_success(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "tests").mkdir()
            (root / "tests" / "test_empty.py").write_text(
                "import unittest\nclass T(unittest.TestCase):\n    pass\n", encoding="utf-8")
            r = tw.verify_no_zero_success(root / "tests", root=root)
            self.assertEqual(r["tests_run"], 0)
            self.assertFalse(r["zero_tests_is_success"])


if __name__ == "__main__":
    unittest.main()
