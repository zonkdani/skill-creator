#!/usr/bin/env python3
"""Context selection for large repositories.

Selects the most relevant files for a task given a query and/or a set of
changed files, while respecting an approximate token budget. Emits a
context bundle (JSON or human-readable) that an agent can load.

CLI:
    python3 context_builder.py <root> [--query TEXT] [--changed FILE ...]
        [--budget TOKENS] [--index-file PATH] [--json]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import indexer  # noqa: E402
import dependency_graph as dg  # noqa: E402
import impact_analysis as ia  # noqa: E402

AVG_CHARS_PER_TOKEN = 4


def est_tokens(size_bytes: int) -> int:
    return max(1, size_bytes // AVG_CHARS_PER_TOKEN)


def _score_file(rel: str, entry: dict, query: str) -> float:
    score = 0.0
    q = query.lower()
    if q:
        if q in rel.lower():
            score += 3.0
        for sym in entry.get("symbols", []):
            if q in sym["name"].lower():
                score += 5.0 if sym["kind"] == "function" else 4.0
        for imp in entry.get("imports", []):
            if q in imp.get("module", "").lower():
                score += 1.0
    return score


def build_context(index: dict, root, query: str = "", changed_files=None,
                  budget_tokens: int = 4000) -> dict:
    """Select files relevant to the query / changed files within a budget."""
    root = Path(root)
    files = index.get("files", {})
    changed_files = changed_files or []
    selected = {}  # rel -> reason

    if changed_files:
        impact = ia.analyze_impact(index, root, changed_files)
        for rel in impact["changed_files"]:
            selected[rel] = "changed file"
        for rel in impact["affected_files"]:
            selected.setdefault(rel, "affected by change")
        for rel in impact["related_tests"]:
            selected.setdefault(rel, "related test")

    if query:
        scored = []
        for rel, entry in files.items():
            s = _score_file(rel, entry, query)
            if s > 0:
                scored.append((s, rel))
        scored.sort(reverse=True)
        for s, rel in scored:
            selected.setdefault(rel, f"matches query (score={s:g})")

    if not selected:
        # fall back to entry points: non-test files with fewest dependents
        graph = dg.build_graph(index, root)
        rev = dg.reverse_dependencies(graph)
        candidates = [
            (len(rev.get(rel, [])), rel) for rel, e in files.items() if not e.get("is_test")
        ]
        candidates.sort()
        for _, rel in candidates[:10]:
            selected.setdefault(rel, "entry-point fallback")

    bundle = []
    total = 0
    # prioritize changed files, then affected, then query matches, then fallback
    def reason_rank(reason: str) -> int:
        if reason == "changed file":
            return 0
        if reason.startswith("affected"):
            return 1
        if reason == "related test":
            return 2
        if reason.startswith("matches"):
            return 3
        return 4

    ordered = sorted(selected.items(), key=lambda kv: (reason_rank(kv[1]), kv[0]))
    for rel, reason in ordered:
        entry = files.get(rel)
        if entry is None:
            continue
        t = est_tokens(entry.get("size", 0))
        if total + t > budget_tokens and bundle:
            continue
        bundle.append({
            "path": rel,
            "reason": reason,
            "size": entry.get("size", 0),
            "est_tokens": t,
            "is_test": entry.get("is_test", False),
        })
        total += t

    return {
        "query": query,
        "changed_files": changed_files,
        "budget_tokens": budget_tokens,
        "total_tokens": total,
        "file_count": len(bundle),
        "files": bundle,
    }


def format_human(ctx: dict) -> str:
    lines = [
        f"context bundle: {ctx['file_count']} files, ~{ctx['total_tokens']} tokens "
        f"(budget {ctx['budget_tokens']})",
    ]
    for f in ctx["files"]:
        flag = " [test]" if f["is_test"] else ""
        lines.append(f"  {f['path']}{flag}  ~{f['est_tokens']} tok  ({f['reason']})")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="context_builder",
        description="Select relevant files for a task within a token budget.",
    )
    p.add_argument("root", help="Repository root directory")
    p.add_argument("--query", default="", help="Task / symbol query")
    p.add_argument("--changed", nargs="*", default=[], help="Changed file paths")
    p.add_argument("--budget", type=int, default=4000, help="Approx token budget")
    p.add_argument("--index-file", default=None)
    p.add_argument("--json", action="store_true")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    root = Path(args.root)
    if not root.is_dir():
        print(f"error: '{root}' is not a directory", file=sys.stderr)
        return 2
    index_file = Path(args.index_file) if args.index_file else root / indexer.INDEX_FILENAME
    index = indexer.load_index(index_file)
    if not index:
        index = indexer.index_repository(root, index_file=index_file)
    ctx = build_context(index, root, query=args.query, changed_files=args.changed,
                        budget_tokens=args.budget)
    if args.json:
        print(json.dumps(ctx, indent=2))
    else:
        print(format_human(ctx))
    return 0


if __name__ == "__main__":
    sys.exit(main())
