#!/usr/bin/env python3
"""Cross-skill integration test: all four Muse skills cooperating on one
temporary Python project containing a logic bug, multiple modules,
dependencies and regression tests.

Verifies the recommended order:
  1. identify affected module + related tests (codebase-intelligence)
  2. run failing tests -> detect incorrect behavior (test-driven-development)
  3. analyze the failure traceback (advanced-debugging)
  4. fix the bug
  5. verify the corrected implementation (TDD GREEN)
  6. review the resulting code quality (automated-code-review)
"""

import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
for skill in ("codebase-intelligence", "advanced-debugging",
              "test-driven-development", "automated-code-review"):
    sys.path.insert(0, str(REPO / skill / "scripts"))

import indexer  # noqa: E402
import impact_analysis as ia  # noqa: E402
import result_analyzer as ra  # noqa: E402
import tdd_workflow as tw  # noqa: E402
import trace_parser  # noqa: E402
import error_classifier as ec  # noqa: E402
import root_cause as rc  # noqa: E402
import quality_report as qr  # noqa: E402

BUGGY = (
    "def calculate_total(prices, discount_percent=0):\n"
    "    subtotal = sum(prices)\n"
    "    return subtotal - discount_percent\n"
)
FIXED = (
    "def calculate_total(prices, discount_percent=0):\n"
    "    subtotal = sum(prices)\n"
    "    return subtotal * (1 - discount_percent / 100)\n"
)
CART = (
    "from shop import pricing\n"
    "\n"
    "def checkout(items, discount_percent=0):\n"
    "    prices = [i.price for i in items]\n"
    "    return pricing.calculate_total(prices, discount_percent)\n"
)
MODELS = (
    "class Item:\n"
    "    def __init__(self, name, price):\n"
    "        self.name = name\n"
    "        self.price = price\n"
)
TEST = (
    "import unittest\n"
    "import sys, os\n"
    "sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))\n"
    "from shop import pricing\n"
    "\n"
    "class TestPricing(unittest.TestCase):\n"
    "    def test_ten_percent(self):\n"
    "        self.assertAlmostEqual(pricing.calculate_total([200], 10), 180.0)\n"
    "    def test_no_discount(self):\n"
    "        self.assertEqual(pricing.calculate_total([50, 50]), 100)\n"
)


def build_project(root: Path) -> Path:
    pkg = root / "shop"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "models.py").write_text(MODELS, encoding="utf-8")
    (pkg / "pricing.py").write_text(BUGGY, encoding="utf-8")
    (pkg / "cart.py").write_text(CART, encoding="utf-8")
    tests = root / "tests"
    tests.mkdir()
    (tests / "test_pricing.py").write_text(TEST, encoding="utf-8")
    return root


class TestCrossSkillIntegration(unittest.TestCase):
    def test_full_pipeline(self):
        with tempfile.TemporaryDirectory() as td:
            root = build_project(Path(td))

            # 1. Identify affected module + related tests (codebase-intelligence)
            index = indexer.index_repository(root)
            impact = ia.analyze_impact(index, root, ["shop/pricing.py"])
            self.assertEqual(impact["ranked"][0], "shop/pricing.py")
            self.assertIn("shop/cart.py", impact["affected_files"])
            self.assertIn("tests/test_pricing.py", impact["related_tests"])

            # 2. Detect incorrect behavior: run tests (RED) -> failures
            red = ra.run_unittest(root / "tests", root=root)
            self.assertGreater(red["tests_run"], 0)
            self.assertFalse(red["success"])
            self.assertGreater(red["failures"] + red["errors"], 0)
            red_phase = tw.phase_red(root / "tests", root=root)
            self.assertTrue(red_phase["met"])

            # 3. Analyze the failure traceback (advanced-debugging)
            parsed = trace_parser.parse_trace(red["raw_output"], root=str(root))
            cls = ec.classify_exception(parsed["exception_type"],
                                        parsed["exception_message"], parsed["frames"])
            self.assertIn(cls["category"], ("logic_error", "json_parse", "unknown"))
            hyps = rc.generate_hypotheses(parsed, cls, root=str(root))
            self.assertTrue(all(h["confirmed"] is False for h in hyps))

            # 4. Fix the bug
            (root / "shop" / "pricing.py").write_text(FIXED, encoding="utf-8")

            # 5. Verify the corrected implementation (GREEN)
            green = tw.phase_green(root / "tests", root=root,
                                   baseline_snapshot=red_phase["baseline_snapshot"])
            self.assertTrue(green["met"], msg=str(green["analysis"]))
            self.assertTrue(green["analysis"]["success"])

            # 6. Review the resulting code quality (automated-code-review)
            report = qr.review_project(str(root))
            self.assertIn("findings", report)
            self.assertIn("summary", report)
            # fixed pricing should have no high-severity confirmed defects
            confirmed_high = [f for f in report["findings"]
                              if f["kind"] == "confirmed" and f["severity"] in ("high", "critical")]
            self.assertEqual(confirmed_high, [])


if __name__ == "__main__":
    unittest.main()
