#!/usr/bin/env python3
"""Check test integrity and run trusted unittest suites in fresh interpreters."""
import ast
import json
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

if __name__ != "__main__":
    from rename import Blocked


class Results(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.passed = []
        self.started = []

    def startTest(self, test):
        super().startTest(test)
        self.started.append(test.id())

    def addSuccess(self, test):
        super().addSuccess(test)
        self.passed.append(test.id())


def worker(report):
    sys.path.insert(0, str(Path.cwd()))
    suite = unittest.TestLoader().discover("tests")
    result = Results()
    suite.run(result)
    counts = dict(run=result.testsRun, passed=len(result.passed),
                  skipped=len(result.skipped), failures=len(result.failures),
                  errors=len(result.errors), expected_failures=len(result.expectedFailures),
                  unexpected_successes=len(result.unexpectedSuccesses))
    payload = dict(counts=counts, ok=result.wasSuccessful(),
                   passed=sorted(result.passed), started=sorted(result.started),
                   skipped=sorted(test.id() for test, _ in result.skipped))
    report.write_text(json.dumps(payload), encoding="utf8")


def is_test(path):
    return "tests" in path.parts or path.name.startswith("test") or path.name.endswith("_test.py")


def assertions(trees):
    checks = Counter()
    for path, tree in trees.items():
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert):
                checks[path, "assert"] += 1
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr.startswith("assert") or node.func.attr == "fail":
                    checks[path, node.func.attr] += 1
    return checks


def integrity(before, after):
    if assertions(before) - assertions(after):
        raise Blocked("assertion_removed")
    for path in set(before) | set(after):
        if is_test(path) and (path not in before or path not in after
                              or ast.dump(before[path]) != ast.dump(after[path])):
            raise Blocked("tests_changed")


def run_suite(files, stats, phase):
    with tempfile.TemporaryDirectory() as tmp:
        project = Path(tmp) / "project"
        project.mkdir()
        for path, data in files.items():
            copy = project / path
            copy.parent.mkdir(parents=True, exist_ok=True)
            copy.write_bytes(data)
        if not (project / "tests").is_dir():
            raise Blocked("empty_suite")
        report = Path(tmp) / "result.json"
        try:
            proc = subprocess.run(
                [sys.executable, "-I", "-S", "-B", str(Path(__file__).resolve()), str(report)],
                cwd=project, timeout=30, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        except subprocess.TimeoutExpired:
            raise Blocked("test_timeout") from None
        if proc.returncode or not report.is_file():
            raise Blocked("runner_error")
        result = json.loads(report.read_text(encoding="utf8"))
        stats[phase] = result["counts"]
        if not result["ok"]:
            raise Blocked("tests_failed")
        if not result["started"]:
            raise Blocked("empty_suite")
        if not result["passed"]:
            raise Blocked("no_passing_tests")
        return result


def compare(before, after, stats):
    first = run_suite(before, stats, "before")
    second = run_suite(after, stats, "after")
    if first != second:
        raise Blocked("test_outcomes_changed")


if __name__ == "__main__":
    worker(Path(sys.argv[1]))
