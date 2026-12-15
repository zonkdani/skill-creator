#!/usr/bin/env python3
"""RED / GREEN / REFACTOR orchestration for TDD.

Drives the TDD cycle using in-process unittest runs (no subprocess).
Each phase produces evidence; a phase only advances when its criteria hold.

- RED: tests exist and fail for the intended reason.
- GREEN: the same tests pass and existing tests still pass.
- REFACTOR: behavior preserved (full suite still passes) after cleanup.

CLI:
    python3 tdd_workflow.py red <test-target> [--root PATH] [--json]
    python3 tdd_workflow.py green <test-target> [--root PATH] [--json]
    python3 tdd_workflow.py refactor <test-target> [--root PATH] [--json]
    python3 tdd_workflow.py cycle <test-target> [--root PATH] [--json]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import result_analyzer as ra  # noqa: E402
import test_integrity as ti  # noqa: E402


def phase_red(target, root=None) -> dict:
    """RED: run tests; success criterion = at least one failure AND tests ran."""
    a = ra.run_unittest(target, root=root)
    ok = (not a.get("zero_tests")) and a.get("failures", 0) + a.get("errors", 0) > 0
    return {
        "phase": "RED",
        "criteria": "tests run and at least one fails for the intended reason",
        "met": ok,
        "analysis": _slim(a),
    }


def _integrity_check(root, baseline_snapshot):
    """Compare current test files against a baseline snapshot, if given."""
    if baseline_snapshot is None:
        return None
    snap_root = root if root else "."
    current = ti.snapshot_test_files(snap_root)
    return ti.compare_snapshots(baseline_snapshot, current)


def phase_green(target, root=None, baseline_snapshot=None) -> dict:
    """GREEN: tests pass (passed > 0) and, with a baseline snapshot, test
    integrity holds: no removed files, no weakened/removed assertions."""
    a = ra.run_unittest(target, root=root)
    integrity = _integrity_check(root, baseline_snapshot)
    ok = (not a.get("zero_tests")) and a.get("success")
    if integrity is not None:
        ok = ok and integrity["integrity_ok"]
    result = {
        "phase": "GREEN",
        "criteria": "at least one test passes, zero failures/errors, "
                    "and test integrity holds vs baseline snapshot",
        "met": ok,
        "analysis": _slim(a),
    }
    if integrity is not None:
        result["integrity"] = integrity
    return result


def phase_refactor(target, root=None, baseline=None, baseline_snapshot=None) -> dict:
    """REFACTOR: full suite still passes; behavior preserved vs baseline."""
    a = ra.run_unittest(target, root=root)
    integrity = _integrity_check(root, baseline_snapshot)
    ok = (not a.get("zero_tests")) and a.get("success")
    if integrity is not None:
        ok = ok and integrity["integrity_ok"]
    preserved = True
    if baseline is not None:
        preserved = baseline.get("tests_run") == a.get("tests_run") and a.get("success")
    result = {
        "phase": "REFACTOR",
        "criteria": "full suite passes and test count preserved",
        "met": ok and preserved,
        "behavior_preserved": preserved,
        "analysis": _slim(a),
    }
    if integrity is not None:
        result["integrity"] = integrity
    return result


def _slim(a: dict) -> dict:
    return {k: a.get(k) for k in ("tests_run", "passed", "failures", "errors", "skipped", "success", "zero_tests")}


def full_cycle(target, root=None, baseline_snapshot=None) -> dict:
    """Run RED then GREEN then REFACTOR and report the full cycle."""
    red = phase_red(target, root=root)
    green = phase_green(target, root=root, baseline_snapshot=baseline_snapshot)
    refactor = phase_refactor(target, root=root, baseline=green["analysis"],
                              baseline_snapshot=baseline_snapshot)
    return {
        "target": str(target),
        "phases": [red, green, refactor],
        "red_met": red["met"],
        "green_met": green["met"],
        "refactor_met": refactor["met"],
        "cycle_complete": red["met"] and green["met"] and refactor["met"],
    }


def verify_no_zero_success(target, root=None) -> dict:
    """Explicitly assert that a run with zero tests is reported as failure."""
    a = ra.run_unittest(target, root=root)
    v = ra.analyze_result(a)
    return {
        "tests_run": a.get("tests_run"),
        "verdict": v["verdict"],
        "zero_tests_is_success": a.get("success", False) and a.get("tests_run", 0) == 0,
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="tdd_workflow", description="Drive RED/GREEN/REFACTOR cycles.")
    sub = p.add_subparsers(dest="command", required=True)
    for name, fn in (("red", phase_red), ("green", phase_green), ("refactor", phase_refactor)):
        sp = sub.add_parser(name)
        sp.add_argument("target")
        sp.add_argument("--root", default=None)
        sp.add_argument("--baseline", default=None,
                        help="Baseline snapshot JSON from test_integrity.py snapshot "
                             "(green/refactor: weakened assertions fail the phase)")
        sp.add_argument("--json", action="store_true")
        sp.set_defaults(_fn=fn, _phase=name)
    sc = sub.add_parser("cycle", help="Run the full cycle.")
    sc.add_argument("target")
    sc.add_argument("--root", default=None)
    sc.add_argument("--baseline", default=None,
                    help="Baseline snapshot JSON from test_integrity.py snapshot")
    sc.add_argument("--json", action="store_true")
    sc.set_defaults(_fn=None, _cycle=True)
    return p


def _emit(result, as_json) -> int:
    if as_json:
        print(json.dumps(result, indent=2))
    else:
        if "phases" in result:
            print(f"cycle for {result['target']}: red={result['red_met']} green={result['green_met']} refactor={result['refactor_met']}")
        else:
            print(f"{result['phase']}: met={result['met']} tests_run={result['analysis'].get('tests_run')} failures={result['analysis'].get('failures')}")
    if "phases" in result:
        return 0 if result.get("cycle_complete") else 1
    return 0 if result.get("met") else 1


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    baseline_snapshot = None
    if getattr(args, "baseline", None):
        baseline_snapshot = json.loads(Path(args.baseline).read_text(encoding="utf-8"))
    if getattr(args, "_cycle", False):
        return _emit(full_cycle(args.target, root=args.root,
                                baseline_snapshot=baseline_snapshot), args.json)
    if args._phase == "red":
        result = args._fn(args.target, root=args.root)
    else:
        result = args._fn(args.target, root=args.root,
                          baseline_snapshot=baseline_snapshot)
    return _emit(result, args.json)


if __name__ == "__main__":
    sys.exit(main())
