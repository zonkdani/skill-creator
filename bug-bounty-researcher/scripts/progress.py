#!/usr/bin/env python3
"""Persistent research progress and reusable knowledge log.

State is a JSON file holding program metadata, timestamped steps, linked
findings (with fingerprints), and free-form notes. Keeping it in the project
workspace makes research resumable and reusable across sessions.
"""

import argparse
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dedup


def load_state(path):
    if not os.path.exists(path):
        return {"program": "", "steps": [], "findings": [], "notes": []}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def save_state(path, state):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2)
    os.replace(tmp, path)


def stamp():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def main():
    parser = argparse.ArgumentParser(description="Record research progress and reusable knowledge.")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("init", help="Create a state file for a program")
    p.add_argument("--state", required=True)
    p.add_argument("--program", required=True)
    p = sub.add_parser("record-step", help="Log a completed research step")
    p.add_argument("--state", required=True)
    p.add_argument("--text", required=True)
    p = sub.add_parser("record-note", help="Log a reusable knowledge note")
    p.add_argument("--state", required=True)
    p.add_argument("--text", required=True)
    p = sub.add_parser("link-finding", help="Link a finding JSON into the state (deduplicated)")
    p.add_argument("--state", required=True)
    p.add_argument("--finding", required=True)
    p = sub.add_parser("summary", help="Print a human-readable summary")
    p.add_argument("--state", required=True)
    args = parser.parse_args()

    state = load_state(args.state)
    if args.command == "init":
        state["program"] = args.program
        save_state(args.state, state)
        print(f"initialized state for {args.program} at {args.state}")
        return 0
    if args.command in ("record-step", "record-note"):
        key = "steps" if args.command == "record-step" else "notes"
        state.setdefault(key, []).append({"ts": stamp(), "text": args.text})
        save_state(args.state, state)
        print(f"recorded {args.command}")
        return 0
    if args.command == "link-finding":
        with open(args.finding, encoding="utf-8") as fh:
            finding = json.load(fh)
        finding["fingerprint"] = dedup.fingerprint(finding)
        existing = {f.get("fingerprint") for f in state.get("findings", [])}
        if finding["fingerprint"] in existing:
            print("duplicate-finding-skipped fingerprint=" + finding["fingerprint"])
            return 3
        state.setdefault("findings", []).append(finding)
        save_state(args.state, state)
        print("linked finding fingerprint=" + finding["fingerprint"])
        return 0
    steps = state.get("steps", [])
    notes = state.get("notes", [])
    findings = state.get("findings", [])
    active = [f for f in findings if not dedup.is_false_positive(f)]
    print(f"program: {state.get('program') or '(unset)'}")
    print(f"steps: {len(steps)}  notes: {len(notes)}  findings: {len(findings)} (active: {len(active)})")
    for f in active:
        print(f"  - [{f.get('severity', '?')}] {f.get('title', '(untitled)')} ({f.get('target', '?')})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
