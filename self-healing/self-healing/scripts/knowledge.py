#!/usr/bin/env python3
"""Persistent knowledge base of error signatures and proven solutions.

Stdlib only. Stores only error signatures (normalized, no secrets) and
solution descriptions in a local JSON file. Never stores credentials,
tokens, or raw secret values.
"""

import argparse
import json
import os
import sys
import time

KB_VERSION = 1


def default_kb_path(state_dir=None):
    state_dir = state_dir or os.path.abspath(".self-healing")
    return os.path.join(state_dir, "knowledge.json")


def load_kb(path):
    if not os.path.isfile(path):
        return {"version": KB_VERSION, "entries": []}
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    data.setdefault("version", KB_VERSION)
    data.setdefault("entries", [])
    return data


def save_kb(path, kb):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(kb, fh, indent=2)
    os.replace(tmp, path)


def record(path, signature, category, solution, success):
    """Record an attempt outcome. Returns the updated entry."""
    if not signature or not solution:
        raise ValueError("signature and solution are required")
    kb = load_kb(path)
    entry = None
    for e in kb["entries"]:
        if e["signature"] == signature and e["solution"] == solution:
            entry = e
            break
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    if entry is None:
        entry = {"signature": signature, "category": category, "solution": solution,
                 "attempts": 0, "successes": 0, "created": now, "last_seen": now}
        kb["entries"].append(entry)
    entry["attempts"] += 1
    if success:
        entry["successes"] += 1
    entry["last_seen"] = now
    save_kb(path, kb)
    return entry


def success_rate(entry):
    if entry["attempts"] == 0:
        return 0.0
    return entry["successes"] / entry["attempts"]


def lookup(path, signature, category=None):
    """Return proven solutions for a signature, best first.

    Ranking: solutions with a proven success rank by success rate (ties broken
    by recency), then unproven solutions. Never-proven solutions are still
    returned, flagged, so the agent can try them and record the outcome.
    """
    kb = load_kb(path)
    matches = [e for e in kb["entries"] if e["signature"] == signature]
    if category:
        matches = [e for e in matches if e["category"] == category] or matches
    proven = [e for e in matches if e["successes"] > 0]
    unproven = [e for e in matches if e["successes"] == 0]
    proven.sort(key=lambda e: (success_rate(e), e["last_seen"]), reverse=True)
    unproven.sort(key=lambda e: e["last_seen"], reverse=True)
    return [
        {"solution": e["solution"], "category": e["category"], "attempts": e["attempts"],
         "successes": e["successes"], "success_rate": round(success_rate(e), 3),
         "proven": e["successes"] > 0, "last_seen": e["last_seen"]}
        for e in proven + unproven
    ]


def stats(path):
    kb = load_kb(path)
    entries = kb["entries"]
    return {
        "path": os.path.abspath(path),
        "entries": len(entries),
        "proven": sum(1 for e in entries if e["successes"] > 0),
        "total_attempts": sum(e["attempts"] for e in entries),
        "total_successes": sum(e["successes"] for e in entries),
        "categories": sorted({e["category"] for e in entries}),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Persistent memory of errors and proven fixes.")
    parser.add_argument("--kb", default=default_kb_path(), help="Knowledge base JSON path")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_look = sub.add_parser("lookup", help="Find proven solutions for a signature")
    p_look.add_argument("--signature", required=True)
    p_look.add_argument("--category", default=None)

    p_rec = sub.add_parser("record", help="Record an outcome")
    p_rec.add_argument("--signature", required=True)
    p_rec.add_argument("--category", default="unknown")
    p_rec.add_argument("--solution", required=True)
    p_rec.add_argument("--success", action="store_true", help="Mark as successful (default: failure)")

    sub.add_parser("stats", help="Knowledge base statistics")
    args = parser.parse_args(argv)

    if args.cmd == "lookup":
        print(json.dumps(lookup(args.kb, args.signature, args.category), indent=2))
        return 0
    if args.cmd == "record":
        try:
            entry = record(args.kb, args.signature, args.category, args.solution, args.success)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(entry, indent=2))
        return 0
    if args.cmd == "stats":
        print(json.dumps(stats(args.kb), indent=2))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
