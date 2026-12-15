#!/usr/bin/env python3
"""Git diff analysis and regression-risk estimation for code review.

Parses unified diff text (no subprocess; feed a diff file or stdin) and
flags risky added lines plus estimates regression risk. Never executes code.

CLI:
    python3 diff_reviewer.py <diff-file> [--json]
    python3 diff_reviewer.py - < diff.txt   (read diff from stdin)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

FILE_RE = re.compile(r"^diff --git a/(?P<a>.+) b/(?P<b>.+)$")
HUNK_RE = re.compile(r"^@@ -(?P<old_start>\d+)(,(?P<old_count>\d+))? \+(?P<new_start>\d+)(,(?P<new_count>\d+))? @@")

RISKY_ADDED_PATTERNS = [
    (re.compile(r"^\s*except\s*:\s*$"), "bare-except", "Bare except ditambahkan.", "high"),
    (re.compile(r"^\s*except\s+Exception\s*:\s*pass"), "swallowed-exception", "Exception ditelan (pass).", "high"),
    (re.compile(r"^\s*(print|console\.log)\s*\("), "debug-print", "Debug print ditambahkan.", "medium"),
    (re.compile(r"^\s*import\s+\*"), "wildcard-import", "Wildcard import ditambahkan.", "medium"),
    (re.compile(r"^\s*(open|Path\([^)]*\)\.read_text|read_text)\s*\("), "resource-call", "Panggilan resource tanpa konteks (heuristic).", "low"),
    (re.compile(r"^\s*(assert|self\.assert)"), "assert-in-prod", "Assert di kode produksi (heuristic).", "low"),
]


def parse_unified_diff(text: str) -> dict:
    """Parse a unified diff into per-file added/removed lines with line numbers."""
    files = {}
    current = None
    new_line = 0
    old_line = 0
    for raw in text.splitlines():
        m = FILE_RE.match(raw)
        if m:
            current = m.group("b")
            files[current] = {"added": [], "removed": [], "hunks": 0}
            continue
        if current is None:
            continue
        h = HUNK_RE.match(raw)
        if h:
            files[current]["hunks"] += 1
            new_line = int(h.group("new_start"))
            old_line = int(h.group("old_start"))
            continue
        if raw.startswith("+++") or raw.startswith("---"):
            continue
        if raw.startswith("+"):
            files[current]["added"].append({"line": new_line, "text": raw[1:]})
            new_line += 1
        elif raw.startswith("-"):
            files[current]["removed"].append({"line": old_line, "text": raw[1:]})
            old_line += 1
        else:
            new_line += 1
            old_line += 1
    return files


def analyze_added_lines(files: dict) -> list:
    findings = []
    for fname, data in files.items():
        for a in data["added"]:
            for pattern, cat, desc, sev in RISKY_ADDED_PATTERNS:
                if pattern.search(a["text"]):
                    findings.append({
                        "file": fname,
                        "line": a["line"],
                        "severity": sev,
                        "category": cat,
                        "kind": "heuristic",
                        "explanation": desc,
                        "evidence": a["text"].strip()[:120],
                        "correction": "Tinjau ulang baris yang ditambahkan; hindari pola berisiko.",
                    })
    return findings


def regression_risk(files: dict) -> dict:
    """Estimate regression risk from diff shape (files, lines, test coverage)."""
    total_added = sum(len(d["added"]) for d in files.values())
    total_removed = sum(len(d["removed"]) for d in files.values())
    files_changed = len(files)
    test_files = [f for f in files if "test" in f.lower()]
    tests_touched = len(test_files)
    src_files = files_changed - tests_touched
    # risk score: more changed files/lines and fewer test changes => higher risk
    score = min(100, files_changed * 5 + total_added // 10 + (0 if tests_touched else 15))
    level = "low" if score < 25 else "medium" if score < 60 else "high"
    return {
        "files_changed": files_changed,
        "source_files_changed": src_files,
        "test_files_touched": tests_touched,
        "added_lines": total_added,
        "removed_lines": total_removed,
        "risk_score": score,
        "risk_level": level,
        "explanation": (
            f"{files_changed} berkas berubah ({src_files} sumber, {tests_touched} tes). "
            f"Tanpa perubahan tes, risiko regresi meningkat."
        ),
    }


def review_diff(text: str) -> dict:
    files = parse_unified_diff(text)
    return {
        "files": files,
        "findings": analyze_added_lines(files),
        "regression_risk": regression_risk(files),
    }


def build_parser():
    p = argparse.ArgumentParser(prog="diff_reviewer", description="Analyze a unified diff for review.")
    p.add_argument("diff_file", help="Diff file path, or '-' for stdin")
    p.add_argument("--json", action="store_true")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.diff_file == "-":
        text = sys.stdin.read()
    else:
        text = Path(args.diff_file).read_text(encoding="utf-8", errors="replace")
    result = review_diff(text)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"files changed: {len(result['files'])}")
        rr = result["regression_risk"]
        print(f"regression risk: {rr['risk_level']} (score {rr['risk_score']}) — {rr['explanation']}")
        for f in result["findings"]:
            print(f"  [{f['severity'].upper()}] {f['file']}:{f['line']} {f['category']} — {f['explanation']}")
        print(f"findings: {len(result['findings'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
