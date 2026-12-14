#!/usr/bin/env python3
"""Run the full scientific-research test suite.

Usage: python3 tests/run_tests.py [-v]
Exit code 0 iff every test passes. Optional engines (sympy, z3, lean) are
skipped or degradation-tested when absent; core tests always run.
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def main():
    verbosity = 2 if "-v" in sys.argv else 1
    loader = unittest.TestLoader()
    suite = loader.discover(HERE, pattern="test_*.py")
    runner = unittest.TextTestRunner(verbosity=verbosity)
    result = runner.run(suite)
    print(f"\nRan {result.testsRun} tests: "
          f"{len(result.failures)} failures, {len(result.errors)} errors, "
          f"{len(result.skipped)} skipped")
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
