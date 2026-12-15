#!/usr/bin/env python3
"""Debugging history, repeated-fix detection, and sensitive-info redaction.

Stores failure/fix attempts in a JSON history file, detects repeated
unsuccessful fixes for the same signature, and redacts secrets before
anything is persisted. Never prints secrets.

CLI:
    python3 failure_history.py record <history-file> <signature> <outcome> [--note TEXT]
    python3 failure_history.py show <history-file> [--json]
    python3 failure_history.py repeated <history-file> [--threshold N]
    python3 failure_history.py redact <text>
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

HISTORY_VERSION = 1

# Key names may carry a prefix (MISTRAL_API_KEY, MY_SECRET_TOKEN, ...).
_SECRET_KEY = r"[A-Za-z0-9_-]*(?:api[_-]?key|secret|password|passwd|passphrase|credential|access[_-]?key|private[_-]?key|token)"

REDACTION_PATTERNS = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S), "[PRIVATE_KEY]"),
    (re.compile(r"\b(ghp|gho|ghu|ghs|ghr|github_pat)_[0-9A-Za-z_]{20,}"), "[GITHUB_TOKEN]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[AWS_KEY]"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"), "[GOOGLE_KEY]"),
    (re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{10,}"), "[SLACK_TOKEN]"),
    (re.compile(r"\beyJ[0-9A-Za-z_-]{10,}\.[0-9A-Za-z_-]{10,}\.[0-9A-Za-z_-]{5,}"), "[JWT]"),
    # Bare provider keys, e.g. sk-... / sk-proj-... standing alone in text.
    (re.compile(r"\bsk-[0-9A-Za-z][0-9A-Za-z_-]{7,}"), "[REDACTED]"),
    # JSON style: {"api_key": "value"} (quoted key and value).
    (re.compile(r"(?i)([\"']" + _SECRET_KEY + r"[\"']\s*:\s*)[\"'][^\"']*[\"']"),
     r"\1\"[REDACTED]\""),
    # Quoted assignment: api_key = 'value' / MISTRAL_API_KEY="value"
    (re.compile(r"(?i)\b(" + _SECRET_KEY + r")\b\s*[:=]\s*['\"][^'\"\s]{4,}['\"]"),
     r"\1=[REDACTED]"),
    # Unquoted env/colon style: api_key=value, API_KEY: value,
    # MISTRAL_API_KEY=<32 chars>, password=value. Value must look like a
    # credential (>= 8 non-space chars) so ordinary prose such as
    # "token expired" or "secret: recipe" is left alone.
    (re.compile(r"(?i)\b(" + _SECRET_KEY + r")\b\s*[:=]\s*[^\s'\"<>,;]{8,}"),
     r"\1=[REDACTED]"),
    (re.compile(r"(?i)\b(bearer)\s+[0-9A-Za-z._-]{10,}"), r"\1 [REDACTED]"),
]


def redact(text: str) -> str:
    """Replace sensitive values in text with placeholders. Never returns secrets."""
    out = text
    for pattern, repl in REDACTION_PATTERNS:
        out = pattern.sub(repl, out)
    return out


def load_history(path) -> dict:
    p = Path(path)
    if not p.is_file():
        return {"version": HISTORY_VERSION, "entries": []}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if data.get("version") == HISTORY_VERSION and isinstance(data.get("entries"), list):
            return data
    except (json.JSONDecodeError, OSError, UnicodeDecodeError):
        pass
    return {"version": HISTORY_VERSION, "entries": []}


def save_history(history: dict, path) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(history, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, p)


def record_attempt(path, signature: str, category: str, outcome: str,
                   hypothesis: str = "", note: str = "") -> dict:
    """Record a debugging attempt. outcome in {failed, succeeded, inconclusive}."""
    history = load_history(path)
    # Every persisted free-text field is redacted, signature and category
    # included: a secret pasted into any of them must not reach the file.
    entry = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "signature": redact(signature),
        "category": redact(category),
        "hypothesis": redact(hypothesis),
        "outcome": outcome,
        "note": redact(note),
    }
    history["entries"].append(entry)
    save_history(history, path)
    return entry


def detect_repeated_failures(history: dict, threshold: int = 2) -> list:
    """Return signatures that failed `threshold` or more times without success."""
    stats = {}
    for e in history.get("entries", []):
        sig = e.get("signature", "")
        s = stats.setdefault(sig, {"signature": sig, "category": e.get("category", ""),
                                   "failed": 0, "succeeded": 0})
        if e.get("outcome") == "failed":
            s["failed"] += 1
        elif e.get("outcome") == "succeeded":
            s["succeeded"] += 1
    repeated = []
    for s in stats.values():
        if s["failed"] >= threshold and s["succeeded"] == 0:
            s["repeated_unsuccessful_fixes"] = s["failed"]
            repeated.append(s)
    return sorted(repeated, key=lambda x: x["failed"], reverse=True)


def history_summary(history: dict) -> dict:
    entries = history.get("entries", [])
    by_outcome = {}
    by_category = {}
    for e in entries:
        by_outcome[e.get("outcome", "?")] = by_outcome.get(e.get("outcome", "?"), 0) + 1
        by_category[e.get("category", "?")] = by_category.get(e.get("category", "?"), 0) + 1
    return {
        "total": len(entries),
        "by_outcome": by_outcome,
        "by_category": by_category,
        "repeated_unsuccessful": len(detect_repeated_failures(history)),
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="failure_history", description="Track debugging attempts and detect repeated failures.")
    sub = p.add_subparsers(dest="command", required=True)
    pr = sub.add_parser("record", help="Record an attempt.")
    pr.add_argument("history_file")
    pr.add_argument("signature")
    pr.add_argument("category")
    pr.add_argument("outcome", choices=["failed", "succeeded", "inconclusive"])
    pr.add_argument("--hypothesis", default="")
    pr.add_argument("--note", default="")
    ps = sub.add_parser("show", help="Show history summary.")
    ps.add_argument("history_file")
    ps.add_argument("--json", action="store_true")
    pj = sub.add_parser("repeated", help="List repeated unsuccessful fixes.")
    pj.add_argument("history_file")
    pj.add_argument("--threshold", type=int, default=2)
    pj.add_argument("--json", action="store_true")
    pt = sub.add_parser("redact", help="Redact secrets from text.")
    pt.add_argument("text")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "record":
        entry = record_attempt(args.history_file, args.signature, args.category,
                               args.outcome, hypothesis=args.hypothesis, note=args.note)
        print(json.dumps(entry, indent=2))
        return 0
    if args.command == "show":
        h = load_history(args.history_file)
        s = history_summary(h)
        if args.json:
            print(json.dumps({"summary": s, "entries": h["entries"]}, indent=2))
        else:
            print(f"total entries: {s['total']}")
            print(f"by outcome: {s['by_outcome']}")
            print(f"by category: {s['by_category']}")
            print(f"repeated unsuccessful fixes: {s['repeated_unsuccessful']}")
        return 0
    if args.command == "repeated":
        h = load_history(args.history_file)
        rep = detect_repeated_failures(h, threshold=args.threshold)
        if args.json:
            print(json.dumps(rep, indent=2))
        else:
            if not rep:
                print("no repeated unsuccessful fixes")
            for r in rep:
                print(f"{r['signature']} ({r['category']}): {r['failed']} failed attempts, 0 success")
        return 0
    if args.command == "redact":
        print(redact(args.text))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
