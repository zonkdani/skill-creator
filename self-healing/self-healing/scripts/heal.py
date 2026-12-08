#!/usr/bin/env python3
"""End-to-end self-healing pipeline: diagnose, plan, run, validate, rollback.

Stdlib only. Without --apply the pipeline only diagnoses and reports; it
never mutates anything outside the local state directory. All mutations of
user files go through checkpoints first, and destructive operations always
require explicit user approval (never granted by this script itself).
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import checkpoint as ckpt
import env_detect
import knowledge as kb
import retry as retry_mod
import validate_repair
from diagnose import diagnose

# Ordered strategies per category. approval: "none" = safe to run
# automatically, "user" = requires explicit user approval before execution.
STRATEGY_PLANS = {
    "rate_limit": [
        {"step": "backoff_retry", "detail": "Retry with exponential backoff and jitter; honor Retry-After if present.", "approval": "none"},
        {"step": "serialize_requests", "detail": "Run requests sequentially instead of in parallel.", "approval": "none"},
        {"step": "reduce_payload", "detail": "Shrink request size / context to lower token consumption.", "approval": "none"},
    ],
    "timeout": [
        {"step": "backoff_retry", "detail": "Retry with a larger per-request timeout.", "approval": "none"},
        {"step": "increase_timeout", "detail": "Raise the client timeout setting.", "approval": "none"},
        {"step": "smaller_request", "detail": "Split the task into smaller requests.", "approval": "none"},
    ],
    "network_error": [
        {"step": "backoff_retry", "detail": "Retry; transient network failures usually recover.", "approval": "none"},
        {"step": "check_connectivity", "detail": "Verify local network/DNS before blaming the API.", "approval": "none"},
        {"step": "alternative_endpoint", "detail": "Switch to an alternative endpoint or region if configured.", "approval": "user"},
    ],
    "api_error": [
        {"step": "check_credentials_presence", "detail": "Confirm required credential env vars are set (names only, never values).", "approval": "none"},
        {"step": "fix_request_payload", "detail": "Validate request fields against the API schema.", "approval": "none"},
        {"step": "backoff_retry_5xx", "detail": "For 5xx only: bounded retry with backoff.", "approval": "none"},
        {"step": "alternative_model_or_endpoint", "detail": "Fall back to an alternative model/endpoint.", "approval": "user"},
    ],
    "dependency_error": [
        {"step": "stdlib_fallback", "detail": "Reimplement with the standard library when possible.", "approval": "none"},
        {"step": "find_alternative_tool", "detail": "Use an already-installed tool that provides the same capability.", "approval": "none"},
        {"step": "install_dependency_with_approval", "detail": "Install the missing package ONLY with explicit user approval.", "approval": "user"},
    ],
    "config_error": [
        {"step": "load_defaults", "detail": "Load documented defaults for missing keys.", "approval": "none"},
        {"step": "fix_config_syntax", "detail": "Repair malformed config syntax after a checkpoint.", "approval": "user"},
        {"step": "supply_missing_value", "detail": "Ask the user for the missing value; never guess credentials.", "approval": "user"},
    ],
    "script_error": [
        {"step": "read_traceback_and_fix", "detail": "Read the traceback, fix the root cause in the script after a checkpoint.", "approval": "user"},
        {"step": "add_input_validation", "detail": "Validate inputs and fail fast with clear messages.", "approval": "none"},
        {"step": "rollback_and_retry", "detail": "Roll back to the last checkpoint and retry a different approach.", "approval": "none"},
    ],
    "permission_error": [
        {"step": "request_approval", "detail": "Ask the user; never modify permissions or bypass restrictions.", "approval": "user"},
        {"step": "use_alternative_resource", "detail": "Use a resource the agent is already authorized to access.", "approval": "none"},
    ],
    "unknown": [
        {"step": "collect_more_context", "detail": "Gather full logs/output before acting.", "approval": "none"},
        {"step": "consult_knowledge_base", "detail": "Look up similar past errors and proven solutions.", "approval": "none"},
        {"step": "ask_user", "detail": "Escalate with the diagnosis when no safe strategy applies.", "approval": "user"},
    ],
}


def plan_for(text):
    diag = diagnose(text)
    plan = STRATEGY_PLANS.get(diag["category"], STRATEGY_PLANS["unknown"])
    return {
        "diagnosis": diag,
        "known_solutions": None,  # filled by caller with knowledge lookup
        "ordered_strategies": plan,
        "requires_approval": any(s["approval"] == "user" for s in plan),
    }


def cmd_diagnose(args):
    result = diagnose(args.text)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(json.dumps(result, indent=2))
    return 0


def cmd_plan(args):
    plan = plan_for(args.text)
    plan["known_solutions"] = kb.lookup(kb.default_kb_path(args.state_dir),
                                        plan["diagnosis"]["signature"],
                                        plan["diagnosis"]["category"])
    print(json.dumps(plan, indent=2))
    return 0


def cmd_run(args):
    state_dir = os.path.abspath(args.state_dir)
    os.makedirs(state_dir, exist_ok=True)
    kb_path = kb.default_kb_path(state_dir)
    report = {"cmd": args.cmd, "state_dir": state_dir, "applied": bool(args.apply),
              "steps": [], "ok": False}

    env = env_detect.detect_environment()
    report["environment"] = {"python_version": env["python_version"],
                             "cwd": env["cwd"], "cwd_writable": env["cwd_writable"],
                             "missing_tools": [t for t, p in env["tools"].items() if not p]}

    cp_id = None
    if args.files:
        try:
            cp_id = ckpt.create_checkpoint(state_dir, args.files, label="pre-repair backup for: " + args.cmd)
            report["steps"].append({"step": "checkpoint", "ok": True, "checkpoint": cp_id})
        except (ValueError, FileNotFoundError) as exc:
            report["steps"].append({"step": "checkpoint", "ok": False, "error": str(exc)})
            report["error"] = "checkpoint failed; aborting without touching any files"
            _write_report(state_dir, report)
            print(json.dumps(report, indent=2))
            return 1

    policy = retry_mod.RetryPolicy(max_attempts=args.max_attempts,
                                   max_total_seconds=args.max_total_seconds)
    code, out, err, attempts, category = retry_mod.run_command_with_retry(args.cmd, policy)
    report["steps"].append({"step": "execute", "ok": code == 0, "exit_code": code,
                            "attempts": attempts, "category": category})
    report["ok"] = code == 0

    if code != 0:
        diag = diagnose((err or "") + (out or ""))
        report["diagnosis"] = diag
        report["known_solutions"] = kb.lookup(kb_path, diag["signature"], diag["category"])
        plan = plan_for((err or "") + (out or ""))
        plan["known_solutions"] = report["known_solutions"]
        report["plan"] = plan
        report["steps"].append({"step": "diagnose", "ok": True, "category": diag["category"]})
        if not args.apply:
            report["steps"].append({"step": "repair", "ok": False,
                                    "note": "dry-run: no repair applied (rerun with --apply after user approval)"})
            kb.record(kb_path, diag["signature"], diag["category"],
                      "diagnosed; awaiting approved repair", success=False)
            _write_report(state_dir, report)
            print(json.dumps(report, indent=2))
            return 1

    checks = list(args.validate_cmd)
    if args.apply or code == 0:
        validation = validate_repair.validate(args.cmd if code == 0 else None, checks)
        report["validation"] = validation
        report["ok"] = validation["ok"]
        report["steps"].append({"step": "validate", "ok": validation["ok"],
                                "passed": validation["passed"], "total": validation["total"]})
        if code == 0:
            from diagnose import signature_for, normalize_signature
            sig = signature_for("success", args.cmd)
            kb.record(kb_path, sig, "success", "command succeeded: " + args.cmd, success=True)

    _write_report(state_dir, report)
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


def cmd_rollback(args):
    state_dir = os.path.abspath(args.state_dir)
    try:
        report = ckpt.rollback(state_dir, args.checkpoint)
    except (FileNotFoundError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0


def _write_report(state_dir, report):
    with open(os.path.join(state_dir, "last-report.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Self-healing pipeline orchestrator.")
    parser.add_argument("--state-dir", default=ckpt.default_state_dir())
    parser.add_argument("--json", action="store_true")
    sub = parser.add_subparsers(dest="action", required=True)

    p_diag = sub.add_parser("diagnose", help="Classify error text")
    p_diag.add_argument("--text", required=True)

    p_plan = sub.add_parser("plan", help="Ordered repair strategy for error text")
    p_plan.add_argument("--text", required=True)

    p_run = sub.add_parser("run", help="Run a command through the healing pipeline")
    p_run.add_argument("--cmd", required=True)
    p_run.add_argument("--files", nargs="*", default=[], help="Files to checkpoint before running")
    p_run.add_argument("--validate-cmd", action="append", default=[], help="Regression check (repeatable)")
    p_run.add_argument("--apply", action="store_true", help="Allow approved repair steps (still no destructive ops)")
    p_run.add_argument("--max-attempts", type=int, default=5)
    p_run.add_argument("--max-total-seconds", type=float, default=300.0)

    p_rb = sub.add_parser("rollback", help="Roll back to a checkpoint")
    p_rb.add_argument("--checkpoint", required=True)

    args = parser.parse_args(argv)
    if args.action == "diagnose":
        return cmd_diagnose(args)
    if args.action == "plan":
        return cmd_plan(args)
    if args.action == "run":
        return cmd_run(args)
    if args.action == "rollback":
        return cmd_rollback(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
