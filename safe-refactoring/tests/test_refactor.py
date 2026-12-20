#!/usr/bin/env python3
"""Offline regression tests with real source files and unittest subprocesses."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from project import check_imports, replace, snapshot
from rename import Blocked, plan


SOURCE = "def double(x):\n    result = x * 2\n    return result\n"
TEST = """import unittest
import calc
class TestMath(unittest.TestCase):
    def test_double(self):
        self.assertEqual(calc.double(3), 6)
        self.assertEqual(calc.double(4), 8)
"""


class RenameTests(unittest.TestCase):
    def test_nested_reads_and_shadowing(self):
        data = b"""def outer():
    value = 2
    def closure():
        return value
    def shadow(value=value):
        return value
    return closure(), shadow()
def sibling():
    value = 7
    return value
"""
        result, edits = plan(data, "value", "total", "outer")
        self.assertEqual(result, data.replace(b"value = 2", b"total = 2")
                         .replace(b"return value", b"return total", 1)
                         .replace(b"value=value", b"value=total"))
        self.assertEqual([row for row, _, _ in edits], [2, 4, 5])

    def test_nested_binding_selected_by_scope(self):
        data = b"def f():\n x = 1\n def g():\n  x = 2\n  return x\n return x\n"
        changed, _ = plan(data, "x", "y", "f.g")
        self.assertEqual(changed, data.replace(b"x = 2\n  return x", b"y = 2\n  return y"))

    def test_recursive_async_definition(self):
        data = b"async def again(n):\n return await again(n-1) if n else 0\n"
        changed, edits = plan(data, "again", "repeat")
        self.assertEqual(changed, data.replace(b"again", b"repeat"))
        self.assertEqual(edits, [(1, 10, "definition"), (2, 14, "load")])

    def test_preserve_format_and_utf8_offsets(self):
        data = 'x = 1  # x\r\ns = "é x" + str(x)\r\n'.encode()
        self.assertEqual(plan(data, "x", "amount")[0],
                         'amount = 1  # x\r\ns = "é x" + str(amount)\r\n'.encode())

    def test_assignment_and_import_collisions(self):
        for data in (b"x=1\ny=2", b"import math as y\nx=1"):
            with self.subTest(data=data), self.assertRaisesRegex(Blocked, "name_conflict"):
                plan(data, "x", "y")

    def test_inner_capture(self):
        with self.assertRaisesRegex(Blocked, "name_conflict"):
            plan(b"x=1\ndef f(y):\n return x+y", "x", "y")

    def test_new_binding_would_capture_free_reference(self):
        with self.assertRaisesRegex(Blocked, "name_conflict"):
            plan(b"x=1\ndef f():\n return y", "x", "y")

    def test_reject_ambiguous_or_unsupported_bindings(self):
        for data in (b"from a import x", b"x=1\nprint(locals())", b"x=1\ny=[x for x in z]",
                     b"x=1\ndef f():\n global x", b"x=1\n__all__=['x']",
                     b"def x(): pass\ndef x(): pass", b"x=1\ny:'x'"):
            with self.subTest(data=data), self.assertRaises(Blocked):
                plan(data, "x", "y")

    def test_parameter_and_keyword_refused(self):
        with self.assertRaises(Blocked):
            plan(b"def f(x): return x", "x", "y", "f")
        with self.assertRaises(Blocked):
            plan(b"x=1", "x", "class")

    def test_package_imports(self):
        files = {Path("p/__init__.py"): b"", Path("p/a.py"): b"x=2",
                 Path("p/b.py"): b"from .a import x as y\nfrom . import a"}
        self.assertEqual(len(check_imports(files)), 3)
        files[Path("p/a.py")] = b"z=2"
        with self.assertRaisesRegex(Blocked, "broken_import"):
            check_imports(files)

    def test_missing_modules(self):
        for code in (b"import absent_module", b"from ..x import y", b"from missing import name"):
            with self.subTest(code=code), self.assertRaisesRegex(Blocked, "broken"):
                check_imports({Path("a.py"): code})

    def test_shadow_builtin_and_wildcard_are_blocked(self):
        with self.assertRaisesRegex(Blocked, "name_conflict"):
            plan(b"x = 1", "x", "len")
        with self.assertRaisesRegex(Blocked, "wildcard_import"):
            check_imports({Path("a.py"): b"from math import *"})

    def test_ambiguous_encoding_refused(self):
        with self.assertRaisesRegex(Blocked, "unsupported_encoding"):
            check_imports({Path("a.py"): b"# coding: latin-1\nx = 1"})


class CommandTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "before"
        self.other = self.root.with_name("after")
        for root in (self.root, self.other):
            (root / "tests").mkdir(parents=True)
            (root / "calc.py").write_text(SOURCE)
            (root / "tests/test_calc.py").write_text(TEST)
        self.source = self.root / "calc.py"
        self.test_file = self.root / "tests/test_calc.py"
        self.candidate = self.other / "calc.py"
        self.candidate_test = self.other / "tests/test_calc.py"
        self.rename = ("rename", self.root, "calc.py", "result", "total", "--scope", "double")
        self.compare = ("compare", self.root, self.other)

    def cli(self, *args, error=None):
        proc = subprocess.run([sys.executable, "-B", SCRIPTS / "refactor.py", *args],
                              capture_output=True, text=True, timeout=75)
        self.assertEqual(proc.stderr, "")
        self.assertEqual(proc.returncode, int(error is not None), proc.stdout)
        report = json.loads(proc.stdout)
        self.assertEqual(report.get("error"), error, report)
        return report

    def test_dry_run_default_and_explicit(self):
        before = snapshot(self.root)
        report = self.cli(*self.rename)
        self.assertEqual(report["status"], "dry_run")
        self.assertEqual(report["edits"], [[2, 4, "store"], [3, 11, "load"]])
        self.assertEqual(report, self.cli(*self.rename, "--dry-run"))
        self.assertEqual(snapshot(self.root), before)
        self.assertNotIn("before", report)

    def test_check_then_atomic_apply(self):
        report = self.cli(*self.rename, "--check")
        self.assertEqual(self.source.read_text(), SOURCE)
        self.assertEqual(report["before"]["passed"], 1)
        self.assertEqual(report["before"], report["after"])
        self.source.chmod(0o750)
        applied = self.cli(*self.rename, "--apply", report["plan_id"])
        self.assertEqual(applied["status"], "applied")
        self.assertEqual(self.source.read_text(), SOURCE.replace("result", "total"))
        self.assertEqual(self.source.stat().st_mode & 0o777, 0o750)
        self.assertEqual(self.test_file.read_text(), TEST)

    def test_internal_function_rename_and_caller(self):
        source = "def _twice(x):\n    return x * 2\ndef double(x):\n    return _twice(x)\n"
        self.source.write_text(source)
        args = ("rename", self.root, "calc.py", "_twice", "_scale")
        preview = self.cli(*args)
        self.assertEqual(preview["edits"], [[1, 4, "definition"], [4, 11, "load"]])
        result = self.cli(*args, "--apply", preview["plan_id"])
        self.assertEqual(result["after"]["passed"], 1)
        self.assertEqual(self.source.read_text(), source.replace("_twice", "_scale"))

    def test_dry_run_does_not_import_target_or_tests(self):
        marker = self.root / "marker"
        side_effect = f"from pathlib import Path\nPath({str(marker)!r}).touch()\n"
        self.source.write_text(side_effect + SOURCE)
        self.test_file.write_text(side_effect + TEST)
        self.cli(*self.rename)
        self.assertFalse(marker.exists())

    def test_no_test_file_or_parent_path_as_target(self):
        for name in ("tests/test_calc.py", "../after/calc.py", self.candidate):
            with self.subTest(name=name):
                self.cli("rename", self.root, name, "x", "y", error="invalid_target")

    def test_test_discovery_error_blocks_comparison(self):
        self.test_file.write_text('raise RuntimeError("failure")\n')
        result = self.cli(*self.rename, "--check", error="tests_failed")
        self.assertEqual(result["before"]["errors"], 1)
        self.assertNotIn("after", result)

    def test_stale_plan_includes_tests(self):
        report = self.cli(*self.rename)
        self.test_file.write_text(TEST + "\n")
        self.cli(*self.rename, "--apply", report["plan_id"], error="stale_plan")
        self.assertEqual(self.source.read_text(), SOURCE)

    def test_change_during_checks(self):
        files = snapshot(self.root)
        self.source.write_text("changed = True")
        with self.assertRaisesRegex(Blocked, "stale_project"):
            replace(self.root, files, Path("calc.py"), b"bad")
        self.assertEqual(self.source.read_text(), "changed = True")

    def test_rename_breaks_from_import(self):
        (self.root / "client.py").write_text("from calc import double as twice")
        self.cli("rename", self.root, "calc.py", "double", "scale", error="broken_import")
        self.assertEqual(self.source.read_text(), SOURCE)

    def test_attribute_reference_refused(self):
        self.cli("rename", self.root, "calc.py", "double", "scale",
                 error="possible_attribute_reference")

    def test_empty_suite_fails(self):
        self.test_file.write_text("import unittest\n")
        report = self.cli(*self.rename, "--check", error="empty_suite")
        self.assertEqual(report["before"]["run"], 0)

    def test_all_skipped_fails_apply(self):
        self.test_file.write_text(TEST.replace("    def test_", '    @unittest.skip("skip")\n    def test_'))
        report = self.cli(*self.rename)
        failed = self.cli(*self.rename, "--apply", report["plan_id"], error="no_passing_tests")
        self.assertEqual(failed["before"]["skipped"], 1)
        self.assertEqual(self.source.read_text(), SOURCE)

    def test_deleted_assertion_even_if_another_passes(self):
        self.candidate_test.write_text(TEST.replace("        self.assertEqual(calc.double(4), 8)", ""))
        self.cli(*self.compare, error="assertion_removed")

    def test_deleted_plain_assert(self):
        self.source.write_text(SOURCE + "assert double(3) == 6\n")
        self.cli(*self.compare, error="assertion_removed")

    def test_replaced_assertion_same_count(self):
        self.candidate_test.write_text(TEST.replace("calc.double(3)", "6"))
        self.cli(*self.compare, error="tests_changed")

    def test_behavior_regression_caught(self):
        self.candidate.write_text(SOURCE.replace("* 2", "+ 2"))
        result = self.cli(*self.compare, error="tests_failed")
        self.assertEqual(result["before"]["passed"], 1)
        self.assertEqual(result["after"]["failures"], 1)

    def test_failed_candidate_blocks_apply(self):
        self.test_file.write_text(TEST + '        self.assertIn("result", calc.double.__code__.co_varnames)\n')
        report = self.cli(*self.rename)
        failed = self.cli(*self.rename, "--apply", report["plan_id"], error="tests_failed")
        self.assertEqual(failed["after"]["failures"], 1)
        self.assertEqual(self.source.read_text(), SOURCE)

    def test_new_skip_with_remaining_pass_rejected(self):
        tests = TEST + """    def test_extra(self):
        if calc.double(0) != 0:
            self.skipTest("skip")
        self.assertEqual(calc.double(0), 0)
"""
        self.test_file.write_text(tests)
        self.candidate_test.write_text(tests)
        self.candidate.write_text(SOURCE.replace("x * 2", "x * 2 or 1"))
        report = self.cli(*self.compare, error="test_outcomes_changed")
        self.assertEqual(report["after"]["skipped"], 1)

    def test_no_user_text_in_output(self):
        secrets = ["ghp_" + "x"*36, "Bearer " + "y"*24, "AKIA" + "Z"*16,
                   "sk-" + "a"*40, "password=" + "example!", "eyJ" + "a"*16 + ".payload.signature"]
        data = " ".join(secrets)
        self.test_file.write_text(TEST + f"        print({data!r})\n        self.fail({data!r})\n")
        failed = self.cli(*self.rename, "--check", error="tests_failed")
        invalid = self.cli(*self.rename, "--invalid", data, error="invalid_arguments")
        self.source.write_text("broken " + data)
        syntax = self.cli(*self.rename, error="invalid_source")
        for value in secrets:
            self.assertNotIn(value, json.dumps([failed, invalid, syntax]))

    @unittest.skipUnless(hasattr(os, "symlink"), "requires symlink support")
    def test_symlink_rejected(self):
        (self.root / "link.py").symlink_to(self.candidate)
        self.cli(*self.rename, error="invalid_file")
