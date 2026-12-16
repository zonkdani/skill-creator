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
        "b29c7b86e1c3db6d737d7b19ed79fde82d46812d87ed1fed3f4594000f6e850d",
    "../scripts/workflow.py":
        "d9b55415038e7ecb92edc66039abe8296ac3b05fd9ca2346b780f139a72b3842",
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
