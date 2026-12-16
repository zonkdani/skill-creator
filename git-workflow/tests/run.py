"""Run all offline tests. A green result requires real execution."""
from pathlib import Path
import sys
import unittest


def passed(result):
    return result.wasSuccessful() and result.testsRun > len(result.skipped)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.discover(str(Path(__file__).parent))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not passed(result):
        print("Suite failed or no active tests ran.", file=sys.stderr)
        sys.exit(1)
