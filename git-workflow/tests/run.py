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
        "57ecc4478f9f9bcb4979f3b3423c67883c51a549458a7025f395d89427f1fcb1",
    "../scripts/workflow.py":
        "9d0904ba6b0b70f50ca1ce7be165f075edff5a47e09c32b5124a0fd8bfd257c3",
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
