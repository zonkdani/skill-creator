#!/usr/bin/env python3
"""Post-repair validation and regression testing.

Stdlib only. Runs the repaired target command plus optional regression
checks and emits a pass/fail JSON report.
"""

import argparse
import json
import subprocess
import sys
import time


def run_one(command, timeout=60):
    start = time.monotonic()
    try:
        proc = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=timeout)
        return {
            "command": command,
            "ok": proc.returncode == 0,
            "exit_code": proc.returncode,
            "stdout": proc.stdout[-2000:],
            "stderr": proc.stderr[-2000:],
            "duration_seconds": round(time.monotonic() - start, 3),
        }
    except subprocess.TimeoutExpired:
        return {"command": command, "ok": False, "exit_code": None,
                "stdout": "", "stderr": f"timed out after {timeout}s",
                "duration_seconds": round(time.monotonic() - start, 3)}


def validate(target_cmd=None, checks=(), timeout=60):
    """Run the target (if given) plus each regression check. Returns a report."""
    results = []
    if target_cmd:
        results.append({"kind": "target", **run_one(target_cmd, timeout)})
    for check in checks:
        results.append({"kind": "regression", **run_one(check, timeout)})
    passed = sum(1 for r in results if r["ok"])
    return {
        "ok": passed == len(results) and bool(results),
        "passed": passed,
        "total": len(results),
        "results": results,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Validate a repair and run regression checks.")
    parser.add_argument("--target-cmd", default=None, help="The repaired command that must now succeed")
    parser.add_argument("--check", action="append", default=[], help="Regression check command (repeatable)")
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if not args.target_cmd and not args.check:
        print("error: provide --target-cmd and/or --check", file=sys.stderr)
        return 2

    report = validate(args.target_cmd, args.check, args.timeout)
    if args.json or not sys.stdout.isatty():
        print(json.dumps(report, indent=2))
    else:
        for r in report["results"]:
            status = "PASS" if r["ok"] else "FAIL"
            print(f"[{status}] ({r['kind']}) {r['command']}")
        print(f"overall: {'PASS' if report['ok'] else 'FAIL'} ({report['passed']}/{report['total']})")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
