#!/usr/bin/env python3
"""Offline tests for the automated-code-review skill."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

import static_analyzer as sa  # noqa: E402
import complexity as cx  # noqa: E402
import duplicate_detector as dd  # noqa: E402
import diff_reviewer as dr  # noqa: E402
import quality_report as qr  # noqa: E402

SAMPLE_BAD = '''import os
import json

def big_func(a, b, c, d, e, f, g):
    try:
        x = open("data.txt")
        if a:
            if b:
                if c:
                    if d:
                        if e:
                            return 1
        return 0
    except:
        pass
'''

SAMPLE_DUP_A = '''def calc_one(items):
    total = 0
    for it in items:
        total += it
        total = total * 1
    return total
'''

SAMPLE_DUP_B = '''def calc_two(items):
    total = 0
    for it in items:
        total += it
        total = total * 1
    return total
'''

DIFF_TEXT = """diff --git a/src/app.py b/src/app.py
--- a/src/app.py
+++ b/src/app.py
@@ -1,3 +1,6 @@
 import os
+def handle():
+    try:
+        pass
+    except:
+        pass
 def main():
     pass
diff --git a/tests/test_app.py b/tests/test_app.py
--- a/tests/test_app.py
+++ b/tests/test_app.py
@@ -1,2 +1,3 @@
 def test_main():
     pass
+def test_new():
+    assert True
"""


class TestStaticAnalyzer(unittest.TestCase):
    def test_unused_imports(self):
        f = sa.analyze_source(SAMPLE_BAD, "bad.py")
        cats = [x["category"] for x in f]
        self.assertIn("unused-import", cats)
        unused = [x for x in f if x["category"] == "unused-import"]
        self.assertTrue(any("json" in x["evidence"] for x in unused))

    def test_bare_except_confirmed(self):
        f = sa.analyze_source(SAMPLE_BAD, "bad.py")
        bare = [x for x in f if x["category"] == "bare-except"]
        self.assertEqual(len(bare), 1)
        self.assertEqual(bare[0]["kind"], "confirmed")
        self.assertEqual(bare[0]["severity"], "high")

    def test_excessive_nesting(self):
        f = sa.analyze_source(SAMPLE_BAD, "bad.py")
        nest = [x for x in f if x["category"] == "excessive-nesting"]
        self.assertTrue(nest)

    def test_resource_management_open_without_with(self):
        f = sa.analyze_source(SAMPLE_BAD, "bad.py")
        res = [x for x in f if x["category"] == "resource-management"]
        self.assertTrue(res)

    def test_open_in_with_not_flagged(self):
        src = "with open('f.txt') as fh:\n    data = fh.read()\n"
        f = sa.analyze_source(src, "ok.py")
        res = [x for x in f if x["category"] == "resource-management"]
        self.assertEqual(res, [])

    def test_too_many_params(self):
        f = sa.analyze_source(SAMPLE_BAD, "bad.py")
        self.assertIn("too-many-params", [x["category"] for x in f])

    def test_syntax_error(self):
        f = sa.analyze_source("def broken(:\n", "x.py")
        self.assertEqual(f[0]["category"], "syntax-error")
        self.assertEqual(f[0]["kind"], "confirmed")

    def test_finding_structure(self):
        f = sa.analyze_source(SAMPLE_BAD, "bad.py")
        for x in f:
            for key in ("file", "line", "severity", "category", "kind",
                        "explanation", "evidence", "correction"):
                self.assertIn(key, x)


class TestComplexity(unittest.TestCase):
    def test_simple_complexity(self):
        src = "def f(x):\n    if x:\n        return 1\n    return 0\n"
        r = cx.complexity_for_source(src, "m.py")
        self.assertEqual(r["functions"][0]["complexity"], 2)

    def test_high_complexity_flagged(self):
        src = "def f(x):\n"
        for i in range(12):
            src += f"    if x == {i}:\n        return {i}\n"
        src += "    return -1\n"
        r = cx.complexity_for_source(src, "m.py", threshold=10)
        self.assertGreater(r["functions"][0]["complexity"], 10)
        self.assertTrue(r["over_threshold"])


class TestDuplicateDetector(unittest.TestCase):
    def test_cross_file_duplicates(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.py").write_text(SAMPLE_DUP_A, encoding="utf-8")
            (root / "b.py").write_text(SAMPLE_DUP_B, encoding="utf-8")
            result = dd.detect_duplicates(str(root), min_lines=4)
            self.assertGreaterEqual(len(result["cross_file"]), 1)
            g = result["cross_file"][0]
            self.assertEqual(g["count"], 2)

    def test_no_duplicates(self):
        src = "def f():\n    return 1\n"
        r = dd.detect_duplicates_in_source(src, "m.py", min_lines=4)
        self.assertEqual(r["duplicates"], [])


class TestDiffReviewer(unittest.TestCase):
    def test_parse_diff(self):
        files = dr.parse_unified_diff(DIFF_TEXT)
        self.assertIn("src/app.py", files)
        self.assertIn("tests/test_app.py", files)
        added = files["src/app.py"]["added"]
        self.assertTrue(any("except:" in a["text"] for a in added))

    def test_risky_added_lines(self):
        result = dr.review_diff(DIFF_TEXT)
        cats = [f["category"] for f in result["findings"]]
        self.assertIn("bare-except", cats)

    def test_regression_risk(self):
        rr = dr.review_diff(DIFF_TEXT)["regression_risk"]
        self.assertEqual(rr["files_changed"], 2)
        self.assertGreaterEqual(rr["test_files_touched"], 1)
        self.assertIn(rr["risk_level"], ("low", "medium", "high"))


class TestQualityReport(unittest.TestCase):
    def test_review_file_structure(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "bad.py"
            p.write_text(SAMPLE_BAD, encoding="utf-8")
            rep = qr.review_file(str(p))
            self.assertIn("findings", rep)
            self.assertIn("summary", rep)
            self.assertGreater(rep["summary"]["total"], 0)
            self.assertIn("recommendations", rep)

    def test_review_project(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.py").write_text(SAMPLE_BAD, encoding="utf-8")
            (root / "b.py").write_text(SAMPLE_DUP_A, encoding="utf-8")
            (root / "c.py").write_text(SAMPLE_DUP_B, encoding="utf-8")
            rep = qr.review_project(str(root))
            cats = {f["category"] for f in rep["findings"]}
            self.assertIn("duplicate-code", cats)
            self.assertGreater(rep["summary"]["total"], 0)

    def test_prioritize_orders_by_severity(self):
        findings = [
            sa.make_finding("f", 1, "low", "x", "e", "v", "c"),
            sa.make_finding("f", 2, "high", "y", "e", "v", "c"),
        ]
        out = qr.prioritize(findings)
        self.assertEqual(out[0]["severity"], "high")

    def test_compare_before_after(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bad = root / "bad.py"
            bad.write_text(SAMPLE_BAD, encoding="utf-8")
            before = qr.review_file(str(bad))
            good = root / "good.py"
            good.write_text("def f():\n    return 1\n", encoding="utf-8")
            after = qr.review_file(str(good))
            cmp = qr.compare_reports(before, after)
            self.assertTrue(cmp["improved"])
            self.assertLess(cmp["after"]["total"], cmp["before"]["total"])

    def test_recommendations_unique(self):
        findings = [sa.make_finding("f", i, "high", "bare-except", "e", "v", "fix it") for i in range(5)]
        recs = qr.recommendations(findings, limit=3)
        self.assertLessEqual(len(recs), 3)
        self.assertEqual(len({r["recommendation"] for r in recs}), len(recs))


class TestIntegrationReviewTempProject(unittest.TestCase):
    """End-to-end: review a temp project, then a cleaned version, and confirm
    the report shows improvement (before/after)."""

    def test_before_after_quality_improves(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "mod.py").write_text(SAMPLE_BAD, encoding="utf-8")
            before = qr.review_project(str(root))
            # fix the file
            fixed = (
                "import json\n\n"
                "def small_func(a):\n"
                "    with open('data.txt') as fh:\n"
                "        return fh.read()\n"
            )
            (root / "mod.py").write_text(fixed, encoding="utf-8")
            after = qr.review_project(str(root))
            cmp = qr.compare_reports(before, after)
            self.assertTrue(cmp["improved"])
            self.assertLess(after["summary"]["total"], before["summary"]["total"])


if __name__ == "__main__":
    unittest.main()
