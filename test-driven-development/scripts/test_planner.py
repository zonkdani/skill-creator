#!/usr/bin/env python3
"""Unit-test planning and boundary-case identification for TDD.

Reads a Python module with AST (never executes it) and proposes a test plan:
per-function cases including normal, boundary, and error cases.

CLI:
    python3 test_planner.py plan <module.py> [--json]
    python3 test_planner.py suggest-name <module.py>
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import sys
from pathlib import Path

BOUNDARY_VALUES = {
    "int": ["0", "-1", "1", "max+1 (large)"],
    "float": ["0.0", "-0.1", "1e308*10 (overflow)"],
    "str": ["''", "'x'", "long string"],
    "list": ["[]", "[item]", "[many items]"],
    "dict": ["{}", "{k: v}"],
    "bool": ["True", "False"],
}


def _annotation_name(node) -> str:
    if node is None:
        return ""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Subscript):
        return _annotation_name(node.value)
    if isinstance(node, ast.Constant):
        return str(node.value)
    return ""


def identify_boundary_cases(func: ast.FunctionDef) -> list:
    """Heuristic boundary cases based on parameter names and annotations."""
    cases = []
    args = func.args
    params = [a.arg for a in args.posonlyargs + args.args]
    if args.vararg:
        params.append("*" + args.vararg.arg)
    defaults = [None] * (len(params) - len(args.defaults)) + list(args.defaults)
    for pname, default in zip(params, defaults):
        ann = ""
        for a in args.posonlyargs + args.args:
            if a.arg == pname:
                ann = _annotation_name(a.annotation)
        low = pname.lower()
        if default is not None:
            cases.append({"case": f"{pname} uses default", "kind": "default",
                          "description": f" Panggil tanpa argumen {pname}."})
        if ann in ("int", "float") or any(k in low for k in ("count", "num", "size", "index", "age", "price", "total", "amount")):
            cases.append({"case": f"{pname}=0", "kind": "boundary", "description": f"Nilai nol untuk {pname}."})
            cases.append({"case": f"{pname} negatif", "kind": "boundary", "description": f"Nilai negatif untuk {pname}."})
            cases.append({"case": f"{pname} besar", "kind": "boundary", "description": f"Nilai sangat besar untuk {pname}."})
        if ann == "str" or any(k in low for k in ("name", "text", "path", "email", "query")):
            cases.append({"case": f"{pname} kosong", "kind": "boundary", "description": f"String kosong untuk {pname}."})
        if ann in ("list", "dict", "tuple", "set") or any(k in low for k in ("items", "values", "data", "args")):
            cases.append({"case": f"{pname} kosong", "kind": "boundary", "description": f" Koleksi kosong untuk {pname}."})
        if any(k in low for k in ("flag", "enabled", "active", "valid")):
            cases.append({"case": f"{pname}=False", "kind": "boundary", "description": f"Kondisi false untuk {pname}."})
    if not params:
        cases.append({"case": "tanpa argumen", "kind": "normal", "description": "Panggil tanpa argumen."})
    return cases


def plan_for_source(source: str, filename: str = "<module>") -> dict:
    """Build a test plan for a module's source."""
    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError as exc:
        return {"error": f"SyntaxError: {exc.msg}", "functions": [], "classes": []}
    functions = []
    classes = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            cases = [
                {"case": "normal", "kind": "normal", "description": f"Perilaku wajar {node.name}."},
            ]
            cases += identify_boundary_cases(node)
            cases.append({"case": "error/None", "kind": "error",
                          "description": f"Nilai balik/error untuk {node.name}."})
            functions.append({"name": node.name, "line": node.lineno, "cases": cases})
        elif isinstance(node, ast.ClassDef):
            methods = []
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    methods.append({"name": sub.name, "line": sub.lineno,
                                    "cases": identify_boundary_cases(sub)})
            classes.append({"name": node.name, "line": node.lineno, "methods": methods})
    return {"module": filename, "functions": functions, "classes": classes}


def plan_for_file(path) -> dict:
    p = Path(path)
    return plan_for_source(p.read_text(encoding="utf-8", errors="replace"), filename=p.name)


def suggest_test_filename(module_path) -> str:
    p = Path(module_path)
    stem = p.stem
    if stem == "__init__":
        stem = p.parent.name
    return f"test_{stem}.py"


def format_human(plan: dict) -> str:
    lines = []
    if plan.get("error"):
        return plan["error"]
    lines.append(f"modul: {plan.get('module')}")
    for f in plan.get("functions", []):
        lines.append(f"  def {f['name']} (line {f['line']}) — {len(f['cases'])} kasus")
        for c in f["cases"]:
            lines.append(f"    [{c['kind']}] {c['case']}: {c['description']}")
    for c in plan.get("classes", []):
        lines.append(f"  class {c['name']} (line {c['line']})")
        for m in c["methods"]:
            lines.append(f"    method {m['name']} — {len(m['cases'])} kasus")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="test_planner", description="Plan unit tests and boundary cases from source.")
    sub = p.add_subparsers(dest="command", required=True)
    pp = sub.add_parser("plan", help="Plan tests for a module.")
    pp.add_argument("module")
    pp.add_argument("--json", action="store_true")
    pp.set_defaults(func=lambda a: _cmd(a, plan_for_file(a.module), a.json))
    ps = sub.add_parser("suggest-name", help="Suggest a test file name.")
    ps.add_argument("module")
    ps.set_defaults(func=lambda a: (print(suggest_test_filename(a.module)), 0)[1])
    return p


def _cmd(args, plan, as_json) -> int:
    if as_json:
        print(json.dumps(plan, indent=2))
    else:
        print(format_human(plan))
    return 0


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
