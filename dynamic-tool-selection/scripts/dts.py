#!/usr/bin/env python3
"""dynamic-tool-selection CLI: discover, classify, select, plan, run, metrics.

Usage:
  dts.py discover [--config CFG] [--refresh] [--json]
  dts.py classify "task text"
  dts.py select "task text" [--budget TOKENS] [--json]
  dts.py plan "task text" | --workflow WF.json [--json]
  dts.py run --workflow WF.json [--resume] [--dry-run] [--approve] [--json]
  dts.py validate --workflow WF.json
  dts.py metrics [--json]
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import classify as classify_mod
import discovery
import plan as plan_mod
import registry as registry_mod
from execute import run_workflow
from metrics import MetricsStore
from permissions import Policy
from selector import select_tool

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CONFIG_PATH = os.path.join(SKILL_ROOT, "assets", "config", "dts.config.example.json")
DEFAULT_POLICY_PATH = os.path.join(SKILL_ROOT, "assets", "config", "policy.example.json")


def state_dir(config_path=None):
    cfg = discovery.load_config(config_path or _default_config_arg())
    return os.path.expanduser(cfg.get("state_dir", "~/.muse/dynamic-tool-selection"))


def _default_config_arg():
    env = os.environ.get("DTS_CONFIG")
    if env:
        return env
    if os.path.isfile(DEFAULT_CONFIG_PATH):
        return DEFAULT_CONFIG_PATH
    return None


def _load_everything(args):
    cfg = discovery.load_config(getattr(args, "config", None) or _default_config_arg())
    sdir = os.path.expanduser(cfg.get("state_dir", "~/.muse/dynamic-tool-selection"))
    reg_path = os.path.join(sdir, "registry.json")
    if os.path.isfile(reg_path):
        reg = registry_mod.load_registry(reg_path)
    else:
        reg = discovery.discover_all(cfg, registry_path=reg_path)
    metrics = MetricsStore(os.path.join(sdir, "metrics.json"))
    policy = Policy.from_file(getattr(args, "policy", None) or cfg.get("policy_path") or DEFAULT_POLICY_PATH)
    weights = cfg.get("weights")
    return cfg, reg, metrics, policy, weights, sdir


def _emit(obj, as_json):
    if as_json:
        print(json.dumps(obj, indent=2))
    else:
        print(json.dumps(obj, indent=2))


def cmd_discover(args):
    cfg = discovery.load_config(args.config or _default_config_arg())
    sdir = os.path.expanduser(cfg.get("state_dir", "~/.muse/dynamic-tool-selection"))
    reg_path = os.path.join(sdir, "registry.json")
    if args.refresh and os.path.isfile(reg_path):
        reg = registry_mod.load_registry(reg_path)
        added = discovery.refresh_new_skills(reg, cfg)
        reg["generated_at"] = __import__("time").strftime("%Y-%m-%dT%H:%M:%SZ", __import__("time").gmtime())
        registry_mod.save_registry(reg_path, reg)
        out = {"refreshed": True, "new_capabilities": added, "total": len(reg["capabilities"])}
    else:
        reg = discovery.discover_all(cfg, registry_path=reg_path)
        out = {
            "refreshed": False,
            "total": len(reg["capabilities"]),
            "by_kind": _count_by_kind(reg),
            "capabilities": reg["capabilities"],
        }
    _emit(out, args.json)
    return 0


def _count_by_kind(reg):
    counts = {}
    for cap in reg["capabilities"]:
        counts[cap["kind"]] = counts.get(cap["kind"], 0) + 1
    return counts


def cmd_classify(args):
    ranked = classify_mod.classify(args.task, top_k=args.top or 5)
    _emit({"task": args.task, "categories": [{"category": c, "score": s} for c, s in ranked]}, args.json)
    return 0


def cmd_select(args):
    cfg, reg, metrics, policy, weights, sdir = _load_everything(args)
    sel = select_tool(args.task, reg, metrics, weights=weights, policy=policy, token_budget=args.budget)
    _emit(sel, args.json)
    return 0


def cmd_plan(args):
    cfg, reg, metrics, policy, weights, sdir = _load_everything(args)
    if args.workflow:
        with open(args.workflow, encoding="utf-8") as fh:
            wf = json.load(fh)
        errors = plan_mod.validate_workflow(wf)
        if errors:
            print("ERROR: " + "; ".join(errors), file=sys.stderr)
            return 1
        levels = plan_mod.topo_levels(wf["steps"])
        out = {"valid": True, "parallel_levels": levels}
    else:
        wf = plan_mod.plan_workflow(args.task, reg, metrics, policy)
        levels = plan_mod.topo_levels(wf["steps"])
        out = {"valid": True, "workflow": wf, "parallel_levels": levels}
    _emit(out, args.json)
    return 0


def cmd_run(args):
    cfg, reg, metrics, policy, weights, sdir = _load_everything(args)
    with open(args.workflow, encoding="utf-8") as fh:
        wf = json.load(fh)
    report = run_workflow(
        wf, reg, metrics, policy, sdir,
        run_id=args.run_id,
        resume=args.resume, dry_run=args.dry_run, approved=args.approve,
        token_budget=cfg.get("token_budget"),
        max_parallel=cfg.get("max_parallel"),
    )
    _emit(report, args.json)
    return 0 if report["status"] in ("success", "partial") else 1


def cmd_validate(args):
    with open(args.workflow, encoding="utf-8") as fh:
        wf = json.load(fh)
    errors = plan_mod.validate_workflow(wf)
    if errors:
        for e in errors:
            print("ERROR " + e)
        return 1
    print("OK: workflow is valid; levels: " + json.dumps(plan_mod.topo_levels(wf["steps"])))
    return 0


def cmd_metrics(args):
    cfg, reg, metrics, policy, weights, sdir = _load_everything(args)
    _emit(metrics.summary(), args.json)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="dts.py", description="dynamic-tool-selection engine CLI")
    parser.add_argument("--config", help="Path to dts config JSON")
    parser.add_argument("--policy", help="Path to policy JSON")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("discover", help="Discover skills, CLI tools, and MCP integrations")
    p.add_argument("--refresh", action="store_true", help="Only add newly installed skills")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_discover)

    p = sub.add_parser("classify", help="Classify a task")
    p.add_argument("task")
    p.add_argument("--top", type=int, default=5)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_classify)

    p = sub.add_parser("select", help="Rank and select tools for a task")
    p.add_argument("task")
    p.add_argument("--budget", type=int, default=None, help="Token budget filter")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_select)

    p = sub.add_parser("plan", help="Plan a workflow (auto from task, or validate a workflow file)")
    p.add_argument("task", nargs="?", default=None)
    p.add_argument("--workflow", help="Workflow JSON file to validate/schedule")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_plan)

    p = sub.add_parser("run", help="Execute a workflow JSON file")
    p.add_argument("--workflow", required=True)
    p.add_argument("--resume", action="store_true", help="Resume from checkpoint")
    p.add_argument("--run-id", default=None,
                   help="Run id for the checkpoint/log (required with --resume to "
                        "continue a previous run; without it each run gets a fresh id "
                        "and --resume cannot find the earlier checkpoint)")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--approve", action="store_true", help="Explicit approval for approval-gated actions")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("validate", help="Validate a workflow JSON file")
    p.add_argument("--workflow", required=True)
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("metrics", help="Show persisted performance metrics and history")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_metrics)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
