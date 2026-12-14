#!/usr/bin/env python3
"""Persistent research session: append-only experiment history + checkpoints.

State lives in a history directory containing:
  history.jsonl   — one JSON object per line: every recorded event
  checkpoints/    — named snapshots of the full state
  session.json    — session metadata (created, budget, seeds)

Stdlib only. Never deletes or rewrites history; failed experiments are
recorded too, so results cannot be silently hidden.
"""

import argparse
import json
import os
import sys
import time

HISTORY_FILE = "history.jsonl"
SESSION_FILE = "session.json"
CHECKPOINT_DIR = "checkpoints"


def _ensure(history_dir):
    os.makedirs(os.path.join(history_dir, CHECKPOINT_DIR), exist_ok=True)
    session_path = os.path.join(history_dir, SESSION_FILE)
    if not os.path.isfile(session_path):
        session = {
            "created_unix": time.time(),
            "budget": {"max_experiments": None, "max_wall_seconds": None},
            "experiments_run": 0,
            "seed": 0,
        }
        with open(session_path, "w", encoding="utf-8") as fh:
            json.dump(session, fh, indent=2)
    return session_path


def _load_session(history_dir):
    return json.load(open(_ensure(history_dir), encoding="utf-8"))


def _append(history_dir, event):
    _ensure(history_dir)
    event = dict(event)
    event["unix"] = time.time()
    with open(os.path.join(history_dir, HISTORY_FILE), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, sort_keys=True) + "\n")


def cmd_init(args):
    session_path = _ensure(args.history)
    session = _load_session(args.history)
    if args.budget_experiments is not None:
        session["budget"]["max_experiments"] = args.budget_experiments
    if args.budget_seconds is not None:
        session["budget"]["max_wall_seconds"] = args.budget_seconds
    if args.seed is not None:
        session["seed"] = args.seed
    with open(session_path, "w", encoding="utf-8") as fh:
        json.dump(session, fh, indent=2)
    _append(args.history, {"type": "session.init", "budget": session["budget"], "seed": session["seed"]})
    print(f"Initialized research history at {os.path.abspath(args.history)}")
    return 0


def cmd_record(args):
    event = {"type": "record", "experiment": args.name, "status": args.status}
    if args.payload:
        with open(args.payload, encoding="utf-8") as fh:
            event["payload"] = json.load(fh)
    _append(args.history, event)
    session = _load_session(args.history)
    if args.status == "success":
        session["experiments_run"] += 1
        with open(os.path.join(args.history, SESSION_FILE), "w", encoding="utf-8") as fh:
            json.dump(session, fh, indent=2)
    print(f"Recorded {args.status} for experiment '{args.name}'")
    return 0


def cmd_checkpoint(args):
    _ensure(args.history)
    state = {
        "session": _load_session(args.history),
        "events": [json.loads(ln) for ln in open(os.path.join(args.history, HISTORY_FILE), encoding="utf-8") if ln.strip()],
    }
    path = os.path.join(args.history, CHECKPOINT_DIR, args.name + ".json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2, sort_keys=True)
    _append(args.history, {"type": "checkpoint", "name": args.name})
    print(f"Checkpoint '{args.name}' saved ({len(state['events'])} events)")
    return 0


def cmd_resume(args):
    _ensure(args.history)
    events = [json.loads(ln) for ln in open(os.path.join(args.history, HISTORY_FILE), encoding="utf-8") if ln.strip()]
    session = _load_session(args.history)
    checkpoints = sorted(os.listdir(os.path.join(args.history, CHECKPOINT_DIR)))
    out = {"session": session, "num_events": len(events), "checkpoints": checkpoints,
           "last_events": events[-args.last:]}
    print(json.dumps(out, indent=2, sort_keys=True))
    return 0


def cmd_summary(args):
    _ensure(args.history)
    events = [json.loads(ln) for ln in open(os.path.join(args.history, HISTORY_FILE), encoding="utf-8") if ln.strip()]
    experiments = {}
    for ev in events:
        if ev.get("type") == "record":
            experiments.setdefault(ev["experiment"], []).append(ev["status"])
    summary = {
        "session": _load_session(args.history),
        "total_events": len(events),
        "experiments": {k: {"runs": len(v), "statuses": v} for k, v in experiments.items()},
    }
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


def cmd_budget_check(args):
    """Exit 0 if within budget, exit 3 if exceeded. Used by run_experiment."""
    session = _load_session(args.history)
    budget = session.get("budget", {})
    exceeded = []
    if budget.get("max_experiments") is not None and session.get("experiments_run", 0) >= budget["max_experiments"]:
        exceeded.append(f"max_experiments={budget['max_experiments']} reached")
    if exceeded:
        print("BUDGET EXCEEDED: " + "; ".join(exceeded), file=sys.stderr)
        return 3
    return 0


def main():
    parser = argparse.ArgumentParser(description="Research session checkpointing and history.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--history", default=".research-history", help="History directory")

    p = sub.add_parser("init", parents=[common])
    p.add_argument("--budget-experiments", type=int)
    p.add_argument("--budget-seconds", type=float)
    p.add_argument("--seed", type=int)
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("record", parents=[common])
    p.add_argument("--name", required=True)
    p.add_argument("--status", required=True, choices=["success", "failed", "falsified", "unverified"])
    p.add_argument("--payload")
    p.set_defaults(func=cmd_record)

    p = sub.add_parser("checkpoint", parents=[common])
    p.add_argument("--name", required=True)
    p.set_defaults(func=cmd_checkpoint)

    p = sub.add_parser("resume", parents=[common])
    p.add_argument("--last", type=int, default=10)
    p.set_defaults(func=cmd_resume)

    p = sub.add_parser("summary", parents=[common])
    p.set_defaults(func=cmd_summary)

    p = sub.add_parser("budget-check", parents=[common])
    p.set_defaults(func=cmd_budget_check)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
