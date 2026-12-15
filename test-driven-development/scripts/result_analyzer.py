#!/usr/bin/env python3
"""Test result analysis for TDD.

Runs unittest suites in-process (no subprocess) and produces a structured
analysis. **Zero executed tests is never classified as success, and neither
is a run where every test was skipped: success requires passed > 0.**

CLI:
    python3 result_analyzer.py run <test-dir-or-file> [--root PATH] [--json]
    python3 result_analyzer.py analyze <result-json> [--json]
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
import unittest
from pathlib import Path


def _purge_project_modules(root) -> None:
    """Drop cached modules that live under root or the system temp dir so
    edited project files are re-imported fresh on every run."""
    import tempfile
    prefixes = [str(Path(root).resolve()) + os.sep,
                os.path.realpath(tempfile.gettempdir()) + os.sep]
    for name, mod in list(sys.modules.items()):
        f = getattr(mod, "__file__", None)
        if f and isinstance(f, str) and any(os.path.realpath(f).startswith(p) for p in prefixes):
            del sys.modules[name]


def _load_module_unique(path: Path):
    import hashlib
    import importlib.util
    key = hashlib.sha256(str(path.resolve()).encode("utf-8")).hexdigest()[:12]
    mod_name = f"tdd_run_{key}_{path.stem}"
    sys.modules.pop(mod_name, None)
    spec = importlib.util.spec_from_file_location(mod_name, str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return module


def run_unittest(target, root=None) -> dict:
    """Load and run tests from a file or directory in-process.

    Returns a JSON-serializable analysis. Never treats tests_run == 0 as success.
    """
    target = Path(target)
    if root:
        root = Path(root).resolve()
        sys.path.insert(0, str(root))
        _purge_project_modules(root)
    else:
        root = target.parent if target.is_file() else target
        root = Path(root).resolve()
        sys.path.insert(0, str(root))
        _purge_project_modules(root)

    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    if target.is_dir():
        for f in sorted(target.rglob("test*.py")):
            module = _load_module_unique(f)
            suite.addTests(loader.loadTestsFromModule(module))
    elif target.is_file():
        module = _load_module_unique(target)
        suite = loader.loadTestsFromModule(module)
    else:
        return {"error": f"target not found: {target}", "tests_run": 0, "success": False}

    stream = io.StringIO()
    runner = unittest.TextTestRunner(stream=stream, verbosity=1)
    result = runner.run(suite)

    tests_run = result.testsRun
    failures = len(result.failures)
    errors = len(result.errors)
    skipped = len(result.skipped)
    passed = tests_run - failures - errors - skipped
    # Skipped tests count toward tests_run in unittest, so tests_run > 0 is
    # not enough: a run where everything was skipped proved nothing.
    success = passed > 0 and failures == 0 and errors == 0
    return {
        "target": str(target),
        "tests_run": tests_run,
        "passed": passed,
        "failures": failures,
        "errors": errors,
        "skipped": skipped,
        "success": success,
        "zero_tests": tests_run == 0,
        "failure_details": [
            {"test": str(t), "message": m.splitlines()[-1] if m else ""}
            for t, m in result.failures
        ],
        "error_details": [
            {"test": str(t), "message": m.splitlines()[-1] if m else ""}
            for t, m in result.errors
        ],
        "skipped_tests": [str(t) for t, _ in result.skipped],
        "raw_output": stream.getvalue(),
    }


def analyze_result(analysis: dict) -> dict:
    """Turn a raw run into a verdict. Zero tests => failure, not success."""
    verdict = {
        "verdict": "pass" if analysis.get("success") else "fail",
        "tests_run": analysis.get("tests_run", 0),
        "note": None,
    }
    if analysis.get("zero_tests"):
        verdict["verdict"] = "fail"
        verdict["note"] = "zero tests executed is never success"
    elif analysis.get("passed", 0) == 0 and analysis.get("skipped", 0) > 0:
        verdict["verdict"] = "fail"
        verdict["note"] = "all tests skipped: no test actually passed"
    elif analysis.get("skipped", 0) > 0 and analysis.get("success"):
        verdict["note"] = f"{analysis['skipped']} test(s) skipped"
    return verdict


def format_human(a: dict) -> str:
    v = analyze_result(a)
    lines = [
        f"target: {a.get('target')}",
        f"tests run: {a.get('tests_run')}  passed: {a.get('passed')}  "
        f"failures: {a.get('failures')}  errors: {a.get('errors')}  skipped: {a.get('skipped')}",
        f"verdict: {v['verdict']}" + (f"  ({v['note']})" if v.get("note") else ""),
    ]
    for f in a.get("failure_details", []):
        lines.append(f"  FAIL {f['test']}: {f['message']}")
    for e in a.get("error_details", []):
        lines.append(f"  ERROR {e['test']}: {e['message']}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="result_analyzer", description="Run and analyze unittest results.")
    sub = p.add_subparsers(dest="command", required=True)
    pr = sub.add_parser("run", help="Run tests and analyze.")
    pr.add_argument("target", help="Test file or directory")
    pr.add_argument("--root", default=None, help="Project root to add to sys.path")
    pr.add_argument("--json", action="store_true")
    pr.set_defaults(func=_cmd_run)
    return p


def _cmd_run(args) -> int:
    a = run_unittest(args.target, root=args.root)
    if args.json:
        out = dict(a)
        out["raw_output"] = a.get("raw_output", "")[:2000]
        print(json.dumps(out, indent=2))
    else:
        print(format_human(a))
    return 0 if a.get("success") else 1


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
