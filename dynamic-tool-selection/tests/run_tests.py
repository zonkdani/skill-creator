#!/usr/bin/env python3
"""Run the full dynamic-tool-selection test suite (stdlib unittest only)."""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
sys.path.insert(0, HERE)


def main():
    loader = unittest.TestLoader()
    suite = loader.discover(HERE, pattern="test_*.py")
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    # Anti-gaming: an empty or all-skipped suite is never a success.
    if result.testsRun == 0 or result.skipped:
        print(f"FAIL: testsRun={result.testsRun} skipped={len(result.skipped)}", file=sys.stderr)
        return 1
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
