#!/usr/bin/env python3
"""Aggregate code-quality findings into a prioritized report.

Combines static_analyzer, complexity, and duplicate_detector findings for a
file or project, supports before/after comparison, and emits confirmed vs
heuristic findings with file/line/severity/explanation/evidence/correction.

CLI:
    python3 quality_report.py review <path> [--json] [--out FILE]
    python3 quality_report.py compare <before.json> <after.json> [--json]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import static_analyzer as sa  # noqa: E402
import complexity as cx  # noqa: E402
import duplicate_detector as dd  # noqa: E402
import diff_reviewer as dr  # noqa: E402

SEVERITY_WEIGHT = {"critical": 4, "high": 3, "medium": 2, "low": 1, "info": 0}


def review_file(path) -> dict:
    p = Path(path)
    source = p.read_text(encoding="utf-8", errors="replace")
    rel = str(p)
    findings = sa.analyze_source(source, rel)
    # complexity findings
    c = cx.complexity_for_source(source, rel)
    for f in c.get("over_threshold", []):
        findings.append(sa.make_finding(
            rel, f["line"], "medium" if f["complexity"] <= 15 else "high", "high-complexity",
            f"Fungsi '{f['name']}' memiliki cyclomatic complexity {f['complexity']}.",
            f"line {f['line']}, complexity {f['complexity']}.",
            "Kurangi percabangan; ekstrak kondisi ke fungsi kecil.",
            kind="heuristic",
        ))
    # duplicate findings (within file)
    d = dd.detect_duplicates_in_source(source, rel)
    for g in d.get("duplicates", []):
        lines = ", ".join(str(b["line"]) for b in g["blocks"])
        findings.append(sa.make_finding(
            rel, g["blocks"][0]["line"], "medium", "duplicate-code",
            f"{g['count']} blok duplikat (hash {g['hash']}) ditemukan.",
            f"line {lines}.",
            "Ekstrak blok duplikat menjadi satu fungsi bersama.",
            kind="heuristic",
        ))
    return {
        "target": str(p),
        "findings": prioritize(findings),
        "summary": summarize(findings),
        "recommendations": recommendations(findings),
    }


def review_project(root) -> dict:
    root = Path(root)
    all_findings = []
    for f in sorted(root.rglob("*.py")):
        if "__pycache__" in f.parts:
            continue
        try:
            source = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        all_findings += sa.analyze_source(source, str(f))
        c = cx.complexity_for_source(source, str(f))
        for fn in c.get("over_threshold", []):
            all_findings.append(sa.make_finding(
                str(f), fn["line"], "medium" if fn["complexity"] <= 15 else "high",
                "high-complexity",
                f"Fungsi '{fn['name']}' complexity {fn['complexity']}.",
                f"line {fn['line']}.", "Kurangi percabangan.", kind="heuristic"))
    dup = dd.detect_duplicates(str(root))
    for g in dup.get("cross_file", []):
        all_findings.append(sa.make_finding(
            g["blocks"][0]["file"], g["blocks"][0]["line"], "medium", "duplicate-code",
            f"{g['count']} blok duplikat lintas berkas (hash {g['hash']}).",
            "; ".join(f"{b['file']}:{b['line']}" for b in g["blocks"]),
            "Ekstrak ke modul bersama.", kind="heuristic"))
    return {
        "target": str(root),
        "findings": prioritize(all_findings),
        "summary": summarize(all_findings),
        "recommendations": recommendations(all_findings),
    }


def prioritize(findings: list) -> list:
    return sorted(findings, key=lambda f: (SEVERITY_WEIGHT.get(f["severity"], 0),
                                          f["file"], f["line"]), reverse=True)


def summarize(findings: list) -> dict:
    by_sev = {}
    by_cat = {}
    by_kind = {}
    for f in findings:
        by_sev[f["severity"]] = by_sev.get(f["severity"], 0) + 1
        by_cat[f["category"]] = by_cat.get(f["category"], 0) + 1
        by_kind[f["kind"]] = by_kind.get(f["kind"], 0) + 1
    return {"total": len(findings), "by_severity": by_sev,
            "by_category": by_cat, "by_kind": by_kind}


def compare_reports(before: dict, after: dict) -> dict:
    """Before/after quality comparison."""
    b = before.get("summary", {})
    a = after.get("summary", {})
    return {
        "before": b,
        "after": a,
        "delta_total": a.get("total", 0) - b.get("total", 0),
        "improved": a.get("total", 0) < b.get("total", 0),
        "by_severity_delta": {
            sev: a.get("by_severity", {}).get(sev, 0) - b.get("by_severity", {}).get(sev, 0)
            for sev in set(list(a.get("by_severity", {})) + list(b.get("by_severity", {})))
        },
        "recommendation": (
            "Kualitas membaik: jumlah temuan menurun."
            if a.get("total", 0) < b.get("total", 0)
            else "Kualitas menurun atau sama: jumlah temuan tidak berkurang."
        ),
    }


def recommendations(findings: list, limit=10) -> list:
    seen = set()
    recs = []
    for f in prioritize(findings):
        key = (f["category"], f["correction"])
        if key in seen:
            continue
        seen.add(key)
        recs.append({
            "severity": f["severity"],
            "category": f["category"],
            "recommendation": f["correction"],
            "example": f"{f['file']}:{f['line']}",
        })
        if len(recs) >= limit:
            break
    return recs


def build_parser():
    p = argparse.ArgumentParser(prog="quality_report", description="Aggregate quality findings.")
    sub = p.add_subparsers(dest="command", required=True)
    pr = sub.add_parser("review", help="Review a file or project.")
    pr.add_argument("path")
    pr.add_argument("--json", action="store_true")
    pr.add_argument("--out", default=None)
    pc = sub.add_parser("compare", help="Compare before/after reports.")
    pc.add_argument("before")
    pc.add_argument("after")
    pc.add_argument("--json", action="store_true")
    return p


def _emit(obj, as_json):
    print(json.dumps(obj, indent=2) if as_json else json.dumps(obj, indent=2))


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "review":
        result = review_file(args.path) if Path(args.path).is_file() else review_project(args.path)
        if args.out:
            Path(args.out).write_text(json.dumps(result, indent=2), encoding="utf-8")
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            s = result["summary"]
            print(f"target: {result['target']}")
            print(f"total findings: {s['total']}  by_kind: {s['by_kind']}  by_severity: {s['by_severity']}")
            for f in result["findings"][:20]:
                print(f"[{f['severity'].upper():<8}] ({f['kind']:<9}) {f['file']}:{f['line']} {f['category']} — {f['explanation']}")
            print("top recommendations:")
            for r in result["recommendations"]:
                print(f"  [{r['severity']}] {r['category']}: {r['recommendation']} (cth: {r['example']})")
        return 0
    if args.command == "compare":
        before = json.loads(Path(args.before).read_text(encoding="utf-8"))
        after = json.loads(Path(args.after).read_text(encoding="utf-8"))
        result = compare_reports(before, after)
        print(json.dumps(result, indent=2))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
