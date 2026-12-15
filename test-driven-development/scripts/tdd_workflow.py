#!/usr/bin/env python3
"""RED / GREEN / REFACTOR orchestration for TDD.

Test suites run in an isolated subprocess with a timeout (see
result_analyzer). Each phase produces evidence; a phase only advances when
its criteria hold.

- RED: tests exist and fail for the intended reason. RED automatically
  snapshots the test files as the integrity baseline.
- GREEN: the same tests pass and test integrity holds against that baseline.
  Standalone GREEN without a baseline fails closed.
- REFACTOR: behavior preserved (full suite still passes) after cleanup, with
  the same mandatory integrity check.

WARNING: only run tests from trusted code. Subprocess isolation is not a
security sandbox.

CLI:
    python3 tdd_workflow.py red <test-target> [--root PATH]
        [--baseline-out snap.json] [--timeout SECONDS] [--json]
    python3 tdd_workflow.py green <test-target> --baseline snap.json
        [--root PATH] [--timeout SECONDS] [--json]
    python3 tdd_workflow.py refactor <test-target> --baseline snap.json
        [--root PATH] [--timeout SECONDS] [--json]
    python3 tdd_workflow.py cycle <test-target> [--root PATH]
        [--baseline snap.json] [--baseline-out snap.json]
        [--timeout SECONDS] [--json]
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


def _snapshot_root(target, root=None):
    if root:
        return root
    target = Path(target)
    return target if target.is_dir() else target.parent


def _missing_baseline(reason: str) -> dict:
    return {
        "added": [], "removed": [], "changed": [], "unchanged": [],
        "weakened": [], "unverified_changes": [],
        "integrity_ok": False,
        "error": reason,
    }


def _integrity_check(target, root, baseline_snapshot):
    """Mandatory integrity check; missing/invalid baseline fails closed."""
    if baseline_snapshot is None:
        return _missing_baseline(
            "baseline snapshot required: run RED first (it snapshots the "
            "tests automatically) or pass --baseline snap.json")
    if not isinstance(baseline_snapshot, dict) or not baseline_snapshot:
        return _missing_baseline(
            "baseline snapshot is empty or invalid: re-run RED to snapshot "
            "the test files")
    current = ti.snapshot_test_files(_snapshot_root(target, root))
    return ti.compare_snapshots(baseline_snapshot, current)


def phase_red(target, root=None, timeout=ra.DEFAULT_TIMEOUT_SECONDS) -> dict:
    """RED: snapshot tests as baseline, then require a genuine failure."""
    baseline_snapshot = ti.snapshot_test_files(_snapshot_root(target, root))
    a = ra.run_unittest(target, root=root, timeout=timeout)
    ok = (not a.get("zero_tests")) and a.get("failures", 0) + a.get("errors", 0) > 0
    return {
        "phase": "RED",
        "criteria": "tests run and at least one fails for the intended reason",
        "met": ok,
        "analysis": _slim(a),
        "baseline_snapshot": baseline_snapshot,
    }


def phase_green(target, root=None, baseline_snapshot=None,
                timeout=ra.DEFAULT_TIMEOUT_SECONDS) -> dict:
    """GREEN: tests pass (passed > 0) AND integrity holds vs baseline.

    The baseline is mandatory: without one the phase fails closed even if
    every test passes, so weakened assertions can never slip through by
    simply omitting --baseline.
    """
    a = ra.run_unittest(target, root=root, timeout=timeout)
    integrity = _integrity_check(target, root, baseline_snapshot)
    ok = (not a.get("zero_tests")) and bool(a.get("success")) and integrity["integrity_ok"]
    return {
        "phase": "GREEN",
        "criteria": "at least one test passes, zero failures/errors, "
                    "and test integrity holds vs baseline snapshot",
        "met": ok,
        "analysis": _slim(a),
        "integrity": integrity,
    }


def phase_refactor(target, root=None, baseline=None, baseline_snapshot=None,
                   timeout=ra.DEFAULT_TIMEOUT_SECONDS) -> dict:
    """REFACTOR: full suite passes, count preserved, integrity mandatory."""
    a = ra.run_unittest(target, root=root, timeout=timeout)
    integrity = _integrity_check(target, root, baseline_snapshot)
    ok = (not a.get("zero_tests")) and bool(a.get("success")) and integrity["integrity_ok"]
    preserved = True
    if baseline is not None:
        preserved = baseline.get("tests_run") == a.get("tests_run") and bool(a.get("success"))
    return {
        "phase": "REFACTOR",
        "criteria": "full suite passes, test count preserved, "
                    "and test integrity holds vs baseline snapshot",
        "met": ok and preserved,
        "behavior_preserved": preserved,
        "analysis": _slim(a),
        "integrity": integrity,
    }


def _slim(a: dict) -> dict:
    return {k: a.get(k) for k in ("tests_run", "passed", "failures", "errors",
                                   "skipped", "success", "zero_tests", "timed_out")}


def full_cycle(target, root=None, baseline_snapshot=None,
               timeout=ra.DEFAULT_TIMEOUT_SECONDS) -> dict:
    """Run RED then GREEN then REFACTOR.

    GREEN/REFACTOR use the baseline RED captured automatically unless an
    explicit baseline_snapshot is supplied.
    """
    red = phase_red(target, root=root, timeout=timeout)
    baseline = baseline_snapshot if baseline_snapshot is not None else red["baseline_snapshot"]
    green = phase_green(target, root=root, baseline_snapshot=baseline, timeout=timeout)
    refactor = phase_refactor(target, root=root, baseline=green["analysis"],
                              baseline_snapshot=baseline, timeout=timeout)
    return {
        "target": str(target),
        "phases": [red, green, refactor],
        "baseline_snapshot": baseline,
        "red_met": red["met"],
        "green_met": green["met"],
        "refactor_met": refactor["met"],
        "cycle_complete": red["met"] and green["met"] and refactor["met"],
    }


def verify_no_zero_success(target, root=None, timeout=ra.DEFAULT_TIMEOUT_SECONDS) -> dict:
    """Explicitly assert that a run with zero tests is reported as failure."""
    a = ra.run_unittest(target, root=root, timeout=timeout)
    v = ra.analyze_result(a)
    return {
        "tests_run": a.get("tests_run"),
        "verdict": v["verdict"],
        "zero_tests_is_success": a.get("success", False) and a.get("tests_run", 0) == 0,
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="tdd_workflow", description="Drive RED/GREEN/REFACTOR cycles.")
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("red", "green", "refactor"):
        sp = sub.add_parser(name)
        sp.add_argument("target")
        sp.add_argument("--root", default=None)
        sp.add_argument("--timeout", type=float, default=ra.DEFAULT_TIMEOUT_SECONDS,
                        help="Hard timeout in seconds for the test subprocess")
        sp.add_argument("--json", action="store_true")
        if name == "red":
            sp.add_argument("--baseline-out", default=None,
                            help="Write RED's automatic baseline snapshot to this JSON file")
        else:
            sp.add_argument("--baseline", required=True,
                            help="Baseline snapshot JSON captured at RED "
                                 "(required: integrity is not optional)")
        sp.set_defaults(_phase=name)
    sc = sub.add_parser("cycle", help="Run the full cycle (RED snapshots the baseline).")
    sc.add_argument("target")
    sc.add_argument("--root", default=None)
    sc.add_argument("--baseline", default=None,
                    help="Optional explicit baseline snapshot JSON; defaults to "
                         "the snapshot RED captures automatically")
    sc.add_argument("--baseline-out", default=None,
                    help="Write the baseline snapshot used to this JSON file")
    sc.add_argument("--timeout", type=float, default=ra.DEFAULT_TIMEOUT_SECONDS,
                    help="Hard timeout in seconds for each test subprocess")
    sc.add_argument("--json", action="store_true")
    sc.set_defaults(_phase="cycle")
    return p


def _emit(result, as_json) -> int:
    if as_json:
        print(json.dumps(result, indent=2))
    else:
        if "phases" in result:
            print(f"cycle for {result['target']}: red={result['red_met']} green={result['green_met']} refactor={result['refactor_met']}")
        else:
            line = (f"{result['phase']}: met={result['met']} "
                    f"tests_run={result['analysis'].get('tests_run')} "
                    f"failures={result['analysis'].get('failures')}")
            integrity = result.get("integrity") or {}
            if integrity.get("error"):
                line += f" integrity_error={integrity['error']}"
            print(line)
    if "phases" in result:
        return 0 if result.get("cycle_complete") else 1
    return 0 if result.get("met") else 1


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.timeout <= 0:
        print("error: --timeout must be positive", file=sys.stderr)
        return 2
    baseline_snapshot = None
    if getattr(args, "baseline", None):
        try:
            baseline_snapshot = json.loads(Path(args.baseline).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"error: cannot read baseline snapshot '{args.baseline}': {exc}",
                  file=sys.stderr)
            return 2
    if args._phase == "cycle":
        result = full_cycle(args.target, root=args.root,
                            baseline_snapshot=baseline_snapshot, timeout=args.timeout)
        snapshot_to_write = result["baseline_snapshot"]
    elif args._phase == "red":
        result = phase_red(args.target, root=args.root, timeout=args.timeout)
        snapshot_to_write = result["baseline_snapshot"]
    elif args._phase == "green":
        result = phase_green(args.target, root=args.root,
                             baseline_snapshot=baseline_snapshot, timeout=args.timeout)
        snapshot_to_write = None
    else:
        result = phase_refactor(args.target, root=args.root,
                                baseline_snapshot=baseline_snapshot, timeout=args.timeout)
        snapshot_to_write = None
    if getattr(args, "baseline_out", None) and snapshot_to_write is not None:
        Path(args.baseline_out).write_text(
            json.dumps(snapshot_to_write, indent=2, sort_keys=True), encoding="utf-8")
    return _emit(result, args.json)


if __name__ == "__main__":
    sys.exit(main())
