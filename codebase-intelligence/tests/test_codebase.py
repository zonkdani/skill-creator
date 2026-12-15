#!/usr/bin/env python3
"""Offline tests for the codebase-intelligence skill."""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

import indexer  # noqa: E402
import dependency_graph as dg  # noqa: E402
import impact_analysis as ia  # noqa: E402
import context_builder as cb  # noqa: E402


def make_shop_project(root: Path) -> Path:
    """Create a small multi-module Python project with a logic bug in pricing."""
    pkg = root / "shop"
    tests = root / "tests"
    pkg.mkdir(parents=True)
    tests.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "models.py").write_text(
        "class Item:\n"
        "    def __init__(self, name, price):\n"
        "        self.name = name\n"
        "        self.price = price\n",
        encoding="utf-8",
    )
    (pkg / "pricing.py").write_text(
        "def calculate_total(prices, discount_percent=0):\n"
        "    subtotal = sum(prices)\n"
        "    # BUG: discount_percent is 0..100 but treated as a fraction\n"
        "    return subtotal - discount_percent\n"
        "\n"
        "def tax(amount, rate=0.1):\n"
        "    return amount * rate\n",
        encoding="utf-8",
    )
    (pkg / "cart.py").write_text(
        "from shop import pricing\n"
        "from shop.models import Item\n"
        "\n"
        "def checkout(items, discount_percent=0):\n"
        "    prices = [i.price for i in items]\n"
        "    return pricing.calculate_total(prices, discount_percent)\n",
        encoding="utf-8",
    )
    (root / "app.py").write_text(
        "from shop.cart import checkout\n"
        "\n"
        "def main():\n"
        "    return checkout([])\n",
        encoding="utf-8",
    )
    (tests / "test_pricing.py").write_text(
        "import unittest\n"
        "from shop import pricing\n"
        "\n"
        "class TestPricing(unittest.TestCase):\n"
        "    def test_ten_percent_discount(self):\n"
        "        self.assertAlmostEqual(pricing.calculate_total([100], 10), 90.0)\n",
        encoding="utf-8",
    )
    return root


class TempProjectMixin:
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        make_shop_project(self.root)

    def tearDown(self):
        self.tmp.cleanup()


class TestHelpers(unittest.TestCase):
    def test_hash_bytes_deterministic(self):
        self.assertEqual(indexer.hash_bytes(b"abc"), indexer.hash_bytes(b"abc"))
        self.assertEqual(len(indexer.hash_bytes(b"abc")), 64)
        self.assertNotEqual(indexer.hash_bytes(b"a"), indexer.hash_bytes(b"b"))

    def test_is_test_file(self):
        self.assertTrue(indexer.is_test_file("tests/test_pricing.py"))
        self.assertTrue(indexer.is_test_file("pkg/test_core.py"))
        self.assertTrue(indexer.is_test_file("pkg/core_test.py"))
        self.assertFalse(indexer.is_test_file("pkg/core.py"))

    def test_should_ignore(self):
        self.assertTrue(indexer.should_ignore("pkg/__pycache__/x.py"))
        self.assertTrue(indexer.should_ignore(".git/config.py"))
        self.assertFalse(indexer.should_ignore("pkg/core.py"))

    def test_parse_symbols(self):
        src = (
            "class A:\n"
            "    def m(self):\n"
            "        pass\n"
            "def f():\n"
            "    async def g():\n"
            "        pass\n"
        )
        parsed = indexer.parse_python_source(src)
        kinds = {s["name"]: s["kind"] for s in parsed["symbols"]}
        self.assertEqual(kinds["A"], "class")
        self.assertEqual(kinds["A.m"], "method")
        self.assertEqual(kinds["f"], "function")
        self.assertEqual(kinds["f.g"], "function")
        self.assertTrue(parsed["symbols"][3]["async"])

    def test_parse_imports(self):
        src = "import os\nimport json as j\nfrom typing import List\nfrom . import sibling\n"
        parsed = indexer.parse_python_source(src)
        mods = {i["module"]: i for i in parsed["imports"]}
        self.assertIn("os", mods)
        self.assertEqual(mods["json"]["names"], ["j"])
        self.assertEqual(mods["typing"]["names"], ["List"])
        self.assertEqual(mods[""]["level"], 1)

    def test_parse_malformed_returns_error(self):
        parsed = indexer.parse_python_source("def broken(:\n")
        self.assertIsNotNone(parsed["error"])
        self.assertIn("SyntaxError", parsed["error"])


class TestIndexer(TempProjectMixin, unittest.TestCase):
    def test_index_repository_counts(self):
        index = indexer.index_repository(self.root)
        self.assertEqual(index["version"], indexer.INDEX_VERSION)
        self.assertEqual(index["file_count"], 6)
        self.assertTrue(index["files"]["tests/test_pricing.py"]["is_test"])
        self.assertFalse(index["files"]["shop/pricing.py"]["is_test"])

    def test_index_has_symbols_and_imports(self):
        index = indexer.index_repository(self.root)
        pricing = index["files"]["shop/pricing.py"]
        names = {s["name"] for s in pricing["symbols"]}
        self.assertIn("calculate_total", names)
        self.assertIn("tax", names)
        cart = index["files"]["shop/cart.py"]
        mods = {i["module"] for i in cart["imports"]}
        self.assertIn("shop", mods)
        self.assertIn("shop.models", mods)

    def test_incremental_reuses_unchanged_hash(self):
        index1 = indexer.index_repository(self.root)
        hash_before = index1["files"]["shop/pricing.py"]["hash"]
        index2 = indexer.index_repository(self.root)
        self.assertEqual(index2["files"]["shop/pricing.py"]["hash"], hash_before)
        # modify file -> hash changes on reindex
        p = self.root / "shop" / "pricing.py"
        p.write_text(p.read_text(encoding="utf-8") + "\n# comment\n", encoding="utf-8")
        index3 = indexer.index_repository(self.root)
        self.assertNotEqual(index3["files"]["shop/pricing.py"]["hash"], hash_before)

    def test_search_symbols_and_paths(self):
        index = indexer.index_repository(self.root)
        sym = indexer.search_symbols(index, "calculate")
        self.assertTrue(any(m["file"] == "shop/pricing.py" for m in sym))
        paths = indexer.search_paths(index, "pricing")
        self.assertIn("shop/pricing.py", paths)

    def test_summarize_human_readable(self):
        index = indexer.index_repository(self.root)
        text = indexer.summarize(index)
        self.assertIn("files indexed: 6", text)
        self.assertIn("symbols:", text)


class TestDependencyGraph(TempProjectMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.index = indexer.index_repository(self.root)
        self.graph = dg.build_graph(self.index, self.root)

    def test_resolve_import_absolute(self):
        imp = {"module": "shop.pricing", "level": 0, "names": ["calculate_total"], "line": 1}
        self.assertEqual(dg.resolve_import("shop/cart.py", imp, self.root), "shop/pricing.py")

    def test_resolve_import_relative(self):
        imp = {"module": "pricing", "level": 1, "names": ["tax"], "line": 1}
        self.assertEqual(dg.resolve_import("shop/cart.py", imp, self.root), "shop/pricing.py")

    def test_build_graph_edges(self):
        edges = self.graph["edges"]
        self.assertIn("shop/pricing.py", edges["shop/cart.py"])
        self.assertIn("shop/cart.py", edges["app.py"])
        self.assertIn("shop/models.py", edges["shop/cart.py"])

    def test_reverse_dependencies(self):
        rev = dg.reverse_dependencies(self.graph)
        self.assertIn("shop/cart.py", rev["shop/pricing.py"])
        self.assertIn("app.py", rev["shop/cart.py"])

    def test_find_cycles_none(self):
        self.assertEqual(dg.find_cycles(self.graph), [])

    def test_find_cycles_detects_cycle(self):
        (self.root / "shop" / "loop_a.py").write_text(
            "from shop import loop_b\n", encoding="utf-8")
        (self.root / "shop" / "loop_b.py").write_text(
            "from shop import loop_a\n", encoding="utf-8")
        idx = indexer.index_repository(self.root)
        g = dg.build_graph(idx, self.root)
        cycles = dg.find_cycles(g)
        flat = [n for c in cycles for n in c]
        self.assertIn("shop/loop_a.py", flat)
        self.assertIn("shop/loop_b.py", flat)

    def test_transitive_dependents(self):
        rev = dg.reverse_dependencies(self.graph)
        deps = dg.transitive_dependents("shop/pricing.py", rev)
        self.assertIn("shop/cart.py", deps)
        self.assertIn("app.py", deps)


class TestImpactAndContext(TempProjectMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.index = indexer.index_repository(self.root)

    def test_find_related_tests_by_import(self):
        tests = ia.find_related_tests(self.index, "shop/pricing.py")
        self.assertIn("tests/test_pricing.py", tests)

    def test_find_related_tests_by_name(self):
        (self.root / "tests" / "test_cart.py").write_text(
            "import unittest\n", encoding="utf-8")
        idx = indexer.index_repository(self.root)
        tests = ia.find_related_tests(idx, "shop/cart.py")
        self.assertIn("tests/test_cart.py", tests)

    def test_analyze_impact_blast_radius(self):
        report = ia.analyze_impact(self.index, self.root, ["shop/pricing.py"])
        self.assertIn("shop/cart.py", report["affected_files"])
        self.assertIn("app.py", report["affected_files"])
        self.assertIn("tests/test_pricing.py", report["related_tests"])
        self.assertEqual(report["ranked"][0], "shop/pricing.py")

    def test_context_builder_selects_changed_and_tests(self):
        ctx = cb.build_context(self.index, self.root, query="pricing",
                               changed_files=["shop/pricing.py"], budget_tokens=4000)
        paths = {f["path"] for f in ctx["files"]}
        self.assertIn("shop/pricing.py", paths)
        self.assertIn("tests/test_pricing.py", paths)
        self.assertLessEqual(ctx["total_tokens"], 4000 + 200)  # slack for single oversized file

    def test_context_builder_respects_budget(self):
        ctx = cb.build_context(self.index, self.root, query="shop", budget_tokens=50)
        self.assertLessEqual(ctx["total_tokens"], 50 + 200)
        self.assertGreaterEqual(ctx["file_count"], 1)


class TestCLI(TempProjectMixin, unittest.TestCase):
    def _run(self, argv):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = indexer.main(argv)
        return code, buf.getvalue()

    def test_cli_index_json(self):
        code, out = self._run(["index", str(self.root), "--json"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["file_count"], 6)

    def test_cli_search(self):
        self._run(["index", str(self.root)])
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = indexer.main(["search", str(self.root), "calculate", "--json"])
        self.assertEqual(code, 0)
        data = json.loads(buf.getvalue())
        self.assertTrue(any(m["file"] == "shop/pricing.py" for m in data["symbols"]))

    def test_cli_dependency_cycles(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = dg.main(["cycles", str(self.root), "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(buf.getvalue())["cycles"], [])

    def test_cli_impact_json(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = ia.main([str(self.root), "shop/pricing.py", "--json"])
        self.assertEqual(code, 0)
        data = json.loads(buf.getvalue())
        self.assertIn("app.py", data["affected_files"])

    def test_cli_context_json(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cb.main([str(self.root), "--query", "pricing", "--changed",
                            "shop/pricing.py", "--json"])
        self.assertEqual(code, 0)
        data = json.loads(buf.getvalue())
        self.assertGreater(data["file_count"], 0)


class TestIntegrationLocateAffected(unittest.TestCase):
    """End-to-end: locate the affected module, its dependents and its tests
    in a temporary project with a logic bug."""

    def test_locate_affected_module_and_tests(self):
        with tempfile.TemporaryDirectory() as td:
            root = make_shop_project(Path(td))
            index = indexer.index_repository(root)
            report = ia.analyze_impact(index, root, ["shop/pricing.py"])
            self.assertEqual(report["ranked"][0], "shop/pricing.py")
            self.assertIn("shop/cart.py", report["affected_files"])
            self.assertIn("app.py", report["affected_files"])
            self.assertIn("tests/test_pricing.py", report["related_tests"])
            ctx = cb.build_context(index, root, changed_files=["shop/pricing.py"])
            paths = {f["path"] for f in ctx["files"]}
            self.assertIn("shop/pricing.py", paths)
            self.assertIn("shop/cart.py", paths)



class TestOversizedFileLimit(unittest.TestCase):
    """Regression: oversized files are skipped/reported, never read whole."""

    def test_oversized_file_skipped_and_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "small.py").write_text("def small():\n    return 1\n", encoding="utf-8")
            (root / "huge.py").write_text(
                "def huge():\n    return 2\n" + "# padding\n" * 500, encoding="utf-8")
            index = indexer.index_repository(root, max_file_size=1024)
            huge = index["files"]["huge.py"]
            self.assertTrue(huge["skipped"])
            self.assertIsNone(huge["hash"])
            self.assertEqual(huge["symbols"], [])
            self.assertIn("exceeds limit 1024", huge["skip_reason"])
            self.assertEqual(index["skipped_count"], 1)
            self.assertFalse(index["files"]["small.py"]["skipped"])
            self.assertIn("small", {s["name"] for s in index["files"]["small.py"]["symbols"]})
            self.assertIn("skipped oversized: 1", indexer.summarize(index))

    def test_default_limit_is_one_mib_and_cli_rejects_nonpositive(self):
        self.assertEqual(indexer.MAX_FILE_SIZE_BYTES, 1024 * 1024)
        with tempfile.TemporaryDirectory() as td:
            import contextlib
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = indexer.main(["index", td, "--max-file-size", "0"])
            self.assertEqual(code, 2)
            self.assertIn("must be positive", err.getvalue())

if __name__ == "__main__":
    unittest.main()
