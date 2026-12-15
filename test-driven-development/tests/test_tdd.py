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
            green = tw.phase_green(root / "tests", root=root,
                                   baseline_snapshot=red["baseline_snapshot"])
            self.assertTrue(green["met"])
            self.assertTrue(green["analysis"]["success"])
            refactor = tw.phase_refactor(root / "tests", root=root, baseline=green["analysis"],
                                         baseline_snapshot=red["baseline_snapshot"])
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


class TestAllSkippedAndWeakenedRegressions(unittest.TestCase):
    """Regressions: all-skipped success and assertion-removal success."""

    def test_all_skipped_is_never_success(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "test_all_skip.py").write_text(
                "import unittest\n"
                "class T(unittest.TestCase):\n"
                "    @unittest.skip('nanti')\n"
                "    def test_a(self): self.assertEqual(1, 2)\n"
                "    @unittest.skip('nanti')\n"
                "    def test_b(self): self.assertEqual(3, 4)\n", encoding="utf-8")
            a = ra.run_unittest(root / "test_all_skip.py", root=root)
            self.assertEqual(a["passed"], 0)
            self.assertEqual(a["skipped"], 2)
            self.assertFalse(a["success"])
            self.assertEqual(ra.analyze_result(a)["verdict"], "fail")
            green = tw.phase_green(root / "test_all_skip.py", root=root)
            self.assertFalse(green["met"])
            import io
            from contextlib import redirect_stdout
            with redirect_stdout(io.StringIO()):
                code = ra.main(["run", str(root / "test_all_skip.py")])
            self.assertEqual(code, 1)

    def _bug_project(self, root: Path) -> str:
        (root / "calc.py").write_text(
            "def add(a, b):\n    return a - b  # BUG\n", encoding="utf-8")
        src = ("import unittest\nfrom calc import add\n"
               "class T(unittest.TestCase):\n"
               "    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n")
        (root / "test_calc.py").write_text(src, encoding="utf-8")
        return src

    def test_assertion_removed_fails_compare_and_green(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._bug_project(root)
            snap_old = ti.snapshot_test_files(root)
            red = tw.phase_red(root / "test_calc.py", root=root)
            self.assertTrue(red["met"])
            # Remove the assertion; do NOT fix the bug.
            (root / "test_calc.py").write_text(
                "import unittest\nfrom calc import add\n"
                "class T(unittest.TestCase):\n"
                "    def test_add(self):\n        add(2, 3)\n", encoding="utf-8")
            snap_new = ti.snapshot_test_files(root)
            cmp_ = ti.compare_snapshots(snap_old, snap_new)
            self.assertFalse(cmp_["integrity_ok"])
            self.assertTrue(cmp_["weakened"])
            old_json, new_json = root / "old.json", root / "new.json"
            old_json.write_text(json.dumps(snap_old), encoding="utf-8")
            new_json.write_text(json.dumps(snap_new), encoding="utf-8")
            import io
            from contextlib import redirect_stdout
            with redirect_stdout(io.StringIO()):
                code = ti.main(["compare", str(old_json), str(new_json), "--json"])
            self.assertEqual(code, 1)
            green = tw.phase_green(root / "test_calc.py", root=root,
                                   baseline_snapshot=snap_old)
            # The weakened test itself passes; integrity is what blocks GREEN.
            self.assertTrue(green["analysis"]["success"])
            self.assertFalse(green["met"])
            self.assertFalse(green["integrity"]["integrity_ok"])

    def test_assertion_value_edited_fails_integrity(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._bug_project(root)
            snap_old = ti.snapshot_test_files(root)
            # Cheat: change expected value to match the buggy output.
            (root / "test_calc.py").write_text(
                "import unittest\nfrom calc import add\n"
                "class T(unittest.TestCase):\n"
                "    def test_add(self):\n        self.assertEqual(add(2, 3), -1)\n",
                encoding="utf-8")
            cmp_ = ti.compare_snapshots(snap_old, ti.snapshot_test_files(root))
            self.assertFalse(cmp_["integrity_ok"])

    def test_adding_assertions_keeps_integrity(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = self._bug_project(root)
            snap_old = ti.snapshot_test_files(root)
            (root / "test_calc.py").write_text(
                src + "    def test_more(self):\n        self.assertEqual(add(1, 1), 2)\n",
                encoding="utf-8")
            cmp_ = ti.compare_snapshots(snap_old, ti.snapshot_test_files(root))
            self.assertTrue(cmp_["integrity_ok"])

    def test_legacy_hash_only_changed_file_unverified(self):
        old = {"test_x.py": "aaa"}
        new = {"test_x.py": "bbb"}
        cmp_ = ti.compare_snapshots(old, new)
        self.assertFalse(cmp_["integrity_ok"])
        self.assertEqual(cmp_["unverified_changes"], ["test_x.py"])



class TestMandatoryBaselineAndSubprocess(unittest.TestCase):
    """Regressions: integrity is mandatory; tests run isolated with timeout."""

    def test_green_and_refactor_without_baseline_fail_closed(self):
        with tempfile.TemporaryDirectory() as td:
            root = make_project(Path(td), FIXED_PRICING)
            green = tw.phase_green(root / "tests", root=root)
            self.assertTrue(green["analysis"]["success"])  # tests pass...
            self.assertFalse(green["met"])                  # ...but no baseline
            self.assertFalse(green["integrity"]["integrity_ok"])
            self.assertIn("baseline snapshot required", green["integrity"]["error"])
            refactor = tw.phase_refactor(root / "tests", root=root)
            self.assertFalse(refactor["met"])
            empty = tw.phase_green(root / "tests", root=root, baseline_snapshot={})
            self.assertFalse(empty["met"])

    def test_red_auto_baseline_blocks_assertion_removal(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "calc.py").write_text(
                "def add(a, b):\n    return a - b  # BUG\n", encoding="utf-8")
            (root / "test_calc.py").write_text(
                "import unittest\nfrom calc import add\n"
                "class T(unittest.TestCase):\n"
                "    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n",
                encoding="utf-8")
            red = tw.phase_red(root / "test_calc.py", root=root)
            self.assertTrue(red["met"])
            self.assertIn("test_calc.py", red["baseline_snapshot"])
            # Cheat: remove assertion instead of fixing the bug.
            (root / "test_calc.py").write_text(
                "import unittest\nfrom calc import add\n"
                "class T(unittest.TestCase):\n"
                "    def test_add(self):\n        add(2, 3)\n", encoding="utf-8")
            green = tw.phase_green(root / "test_calc.py", root=root,
                                   baseline_snapshot=red["baseline_snapshot"])
            self.assertTrue(green["analysis"]["success"])
            self.assertFalse(green["met"])
            self.assertFalse(green["integrity"]["integrity_ok"])

    def test_cli_green_requires_baseline_and_red_writes_it(self):
        with tempfile.TemporaryDirectory() as td:
            root = make_project(Path(td), BUGGY_PRICING)
            import contextlib, io
            # CLI green without --baseline is a usage error, never silent success.
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as cm:
                    tw.main(["green", str(root / "tests"), "--root", str(root)])
            self.assertEqual(cm.exception.code, 2)
            snap = root / "snap.json"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(tw.main(["red", str(root / "tests"), "--root", str(root),
                                          "--baseline-out", str(snap)]), 0)
            self.assertTrue(snap.is_file())
            (root / "pricing.py").write_text(FIXED_PRICING, encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(tw.main(["green", str(root / "tests"), "--root", str(root),
                                          "--baseline", str(snap)]), 0)

    def test_subprocess_isolation_and_counts(self):
        import os
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "test_mixed.py").write_text(
                "import os, unittest\n"
                "os.environ['TDD_CHILD_MARKER'] = '1'\n"
                "class T(unittest.TestCase):\n"
                "    def test_pass(self): self.assertEqual(1, 1)\n"
                "    def test_fail(self): self.assertEqual(1, 2)\n"
                "    @unittest.skip('nanti')\n"
                "    def test_skip(self): self.assertEqual(1, 1)\n", encoding="utf-8")
            a = ra.run_unittest(root / "test_mixed.py", root=root, timeout=30)
            self.assertEqual((a["passed"], a["failures"], a["skipped"]), (1, 1, 1))
            self.assertFalse(a["success"])
            self.assertFalse(a["timed_out"])
            # Child's environment pollution must not reach this process.
            self.assertNotIn("TDD_CHILD_MARKER", os.environ)

    def test_hanging_test_times_out_instead_of_hanging(self):
        import time
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "test_hang.py").write_text(
                "import time, unittest\n"
                "class T(unittest.TestCase):\n"
                "    def test_hang(self): time.sleep(30)\n", encoding="utf-8")
            start = time.monotonic()
            a = ra.run_unittest(root / "test_hang.py", root=root, timeout=0.5)
            elapsed = time.monotonic() - start
            self.assertLess(elapsed, 10)
            self.assertTrue(a["timed_out"])
            self.assertFalse(a["success"])
            self.assertEqual(ra.analyze_result(a)["verdict"], "fail")
            self.assertIn("timed out", ra.analyze_result(a)["note"])

if __name__ == "__main__":
    unittest.main()
