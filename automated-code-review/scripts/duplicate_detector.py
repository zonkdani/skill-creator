#!/usr/bin/env python3
"""Duplicate code detection for the automated-code-review skill.

Normalizes function/class bodies (stripping docstrings and line numbers) and
groups identical or near-identical blocks by AST hash. Never executes code.

CLI:
    python3 duplicate_detector.py <file-or-dir> [--min-lines N] [--json]
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import sys
from pathlib import Path

DEFAULT_MIN_LINES = 6


def _strip_meta(node):
    """Return a normalized AST dump with line numbers and docstrings removed."""
    for n in ast.walk(node):
        for attr in ("lineno", "col_offset", "end_lineno", "end_col_offset"):
            if hasattr(n, attr):
                try:
                    setattr(n, attr, 0)
                except (AttributeError, TypeError):
                    pass
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            n.name = ""
            body = n.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
                    and isinstance(body[0].value.value, str):
                n.body = body[1:] or [ast.Pass()]
    return ast.dump(node, annotate_fields=True, include_attributes=False)


def _block_hash(node) -> str:
    return hashlib.sha256(_strip_meta(node).encode("utf-8")).hexdigest()


def _block_size(node) -> int:
    end = getattr(node, "end_lineno", node.lineno)
    return max(0, end - node.lineno + 1)


def detect_duplicates_in_source(source, rel, min_lines=DEFAULT_MIN_LINES):
    try:
        tree = ast.parse(source, filename=rel)
    except SyntaxError as exc:
        return {"file": rel, "error": str(exc), "duplicates": []}
    blocks = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            size = _block_size(node)
            if size >= min_lines:
                blocks.append({
                    "name": node.name,
                    "kind": "class" if isinstance(node, ast.ClassDef) else "function",
                    "line": node.lineno,
                    "size": size,
                    "hash": _block_hash(node),
                })
    groups = {}
    for b in blocks:
        groups.setdefault(b["hash"], []).append(b)
    duplicates = []
    for h, members in groups.items():
        if len(members) > 1:
            duplicates.append({
                "hash": h[:12],
                "size": members[0]["size"],
                "count": len(members),
                "blocks": [{"name": m["name"], "kind": m["kind"], "line": m["line"], "file": rel}
                           for m in members],
            })
    return {"file": rel, "duplicates": duplicates}


def detect_duplicates(path, min_lines=DEFAULT_MIN_LINES):
    p = Path(path)
    reports = []
    files = [p] if p.is_file() else sorted(p.rglob("*.py"))
    for f in files:
        if "__pycache__" in f.parts:
            continue
        try:
            source = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        r = detect_duplicates_in_source(source, str(f), min_lines)
        if r.get("duplicates"):
            reports.append(r)
    # cross-file duplicates: collect all blocks
    all_blocks = {}
    files2 = [p] if p.is_file() else sorted(p.rglob("*.py"))
    for f in files2:
        if "__pycache__" in f.parts:
            continue
        try:
            source = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        try:
            tree = ast.parse(source, filename=str(f))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if _block_size(node) >= min_lines:
                    all_blocks.setdefault(_block_hash(node), []).append(
                        {"name": node.name, "line": node.lineno, "file": str(f)})
    cross = []
    for h, members in all_blocks.items():
        if len(members) > 1:
            cross.append({"hash": h[:12], "count": len(members), "blocks": members})
    return {"per_file": reports, "cross_file": cross}


def build_parser():
    p = argparse.ArgumentParser(prog="duplicate_detector", description="Detect duplicate code blocks.")
    p.add_argument("path")
    p.add_argument("--min-lines", type=int, default=DEFAULT_MIN_LINES)
    p.add_argument("--json", action="store_true")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    result = detect_duplicates(args.path, min_lines=args.min_lines)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        n = len(result["cross_file"])
        print(f"cross-file duplicate groups: {n}")
        for g in result["cross_file"]:
            print(f"  group {g['hash']} x{g['count']}:")
            for b in g["blocks"]:
                print(f"    {b['file']}:{b['line']} {b['name']}")
        print(f"per-file duplicate groups: {sum(len(r['duplicates']) for r in result['per_file'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
