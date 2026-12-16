"""Run all offline tests. A green result requires real execution.

The test file and the script under test are pinned by SHA-256 so removing
or weakening an assertion cannot turn the suite green. When either file
changes legitimately, update the pinned hash in the same commit.
"""
import hashlib
from pathlib import Path
import sys
import unittest

PINNED = {
    "test_workflow.py":
        "418f5410c2ad208e898fafc33785ff192191b78c1b0d5cfe96bf91d3d4e1cc81",
    "../scripts/workflow.py":
        "b9cdcf15322390c5b6abce9929b23ae623a201ece5de3bbf0fae71cee0149762",
}


def integrity_ok(base=None):
    base = Path(__file__).resolve().parent if base is None else Path(base)
    for relative, expected in PINNED.items():
        try:
            digest = hashlib.sha256((base / relative).read_bytes()).hexdigest()
        except OSError:
            return False
        if digest != expected:
            return False
    return True


def passed(result):
    return result.wasSuccessful() and result.testsRun > len(result.skipped)


if __name__ == "__main__":
    if not integrity_ok():
        print("Suite integrity check failed: pinned test or script changed.",
              file=sys.stderr)
        sys.exit(1)
    suite = unittest.defaultTestLoader.discover(str(Path(__file__).parent))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not passed(result):
        print("Suite failed or no active tests ran.", file=sys.stderr)
        sys.exit(1)
