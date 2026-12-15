#!/usr/bin/env python3
"""Cyclomatic complexity estimation for the automated-code-review skill.

Computes McCabe-style cyclomatic complexity per function using AST (never
executes code). Reports functions over a threshold.

CLI:
    python3 complexity.py <file-or-dir> [--threshold N] [--json]
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import sys
from pathlib import Path

DEFAULT_THRESHOLD = 10

DECISION_NODES = (
    ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler,
    ast.With, ast.AsyncWith, ast.Assert, ast.IfExp,
)
BOOL_OPS = (ast.BoolOp,)


def cyclomatic_complexity(func_node) -> int:
    """McCabe complexity: 1 + number of decision points."""
    complexity = 1
    for node in ast.walk(func_node):
        if isinstance(node, DECISION_NODES):
            complexity += 1
        elif isinstance(node, BOOL_OPS):
            # each additional operand in and/or adds a branch
            complexity += max(0, len(node.values) - 1)
        elif isinstance(node, ast.comprehension):
            complexity += 1
            if node.is_async:
                complexity += 0
    return complexity


def complexity_for_source(source, rel, threshold=DEFAULT_THRESHOLD):
    try:
        tree = ast.parse(source, filename=rel)
    except SyntaxError as exc:
        return [{"file": rel, "error": str(exc), "functions": []}]
    functions = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            c = cyclomatic_complexity(node)
            end = getattr(node, "end_lineno", node.lineno)
            functions.append({
                "name": node.name,
                "line": node.lineno,
                "end_line": end,
                "complexity": c,
                "over_threshold": c > threshold,
            })
    functions.sort(key=lambda f: f["complexity"], reverse=True)
    return {
        "file": rel,
        "functions": functions,
        "max": max((f["complexity"] for f in functions), default=0),
        "average": (sum(f["complexity"] for f in functions) / len(functions)) if functions else 0,
        "over_threshold": [f for f in functions if f["over_threshold"]],
    }


def complexity_for_path(path, threshold=DEFAULT_THRESHOLD):
    p = Path(path)
    reports = []
    files = [p] if p.is_file() else sorted(Path(path).rglob("*.py"))
    for f in files:
        if "__pycache__" in f.parts:
            continue
        try:
            source = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        reports.append(complexity_for_source(source, str(f), threshold))
    return reports


def build_parser():
    p = argparse.ArgumentParser(prog="complexity", description="Cyclomatic complexity report.")
    p.add_argument("path")
    p.add_argument("--threshold", type=int, default=DEFAULT_THRESHOLD)
    p.add_argument("--json", action="store_true")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    reports = complexity_for_path(args.path, threshold=args.threshold)
    if args.json:
        print(json.dumps(reports, indent=2))
    else:
        total_over = 0
        for r in reports:
            if "error" in r:
                print(f"{r['file']}: ERROR {r['error']}")
                continue
            print(f"{r['file']}: max={r['max']} avg={r['average']:.1f}")
            for f in r["over_threshold"]:
                print(f"  {f['name']} (line {f['line']}): complexity {f['complexity']} > {args.threshold}")
            total_over += len(r["over_threshold"])
        print(f"total functions over threshold: {total_over}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
