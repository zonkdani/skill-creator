#!/usr/bin/env python3
"""AST-based static quality analyzer for the automated-code-review skill.

Detects unused imports, excessive nesting, oversized functions, risky exception
handling, missing resource management, and maintainability issues. Each finding
is labeled confirmed (defect) or heuristic (warning). Never executes code.

CLI:
    python3 static_analyzer.py <file-or-dir> [--json]
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import sys
from pathlib import Path

MAX_NESTING = 4
MAX_FUNCTION_LINES = 60
MAX_PARAMS = 6
MAX_LINE_LENGTH = 120

SEVERITY_WEIGHT = {"critical": 4, "high": 3, "medium": 2, "low": 1, "info": 0}


def make_finding(file, line, severity, category, explanation, evidence, correction,
                 kind="heuristic"):
    return {
        "file": file,
        "line": line,
        "severity": severity,
        "category": category,
        "kind": kind,  # "confirmed" | "heuristic"
        "explanation": explanation,
        "evidence": evidence,
        "correction": correction,
    }


def _collect_imported_names(tree):
    names = {}  # local name -> (line, module, original)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                local = alias.asname or alias.name.split(".")[0]
                names[local] = (node.lineno, alias.name, alias.asname or alias.name)
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name == "*":
                    continue
                local = alias.asname or alias.name
                names[local] = (node.lineno, (node.module or ""), alias.name)
    return names


def _collect_used_names(tree):
    used = set()
    all_strings = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            used.add(node.id)
        elif isinstance(node, ast.Attribute):
            pass  # root Name already counted
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            all_strings.add(node.value)
    return used, all_strings


def detect_unused_imports(tree, rel):
    imported = _collect_imported_names(tree)
    used, all_strings = _collect_used_names(tree)
    findings = []
    for local, (line, module, original) in imported.items():
        if local in used:
            continue
        if local in all_strings:  # referenced in __all__ or similar
            continue
        findings.append(make_finding(
            rel, line, "low", "unused-import",
            f"Impor '{original}' dari '{module}' tidak dipakai.",
            f"import di line {line}; nama '{local}' tidak muncul di kode.",
            f"Hapus impor '{original}' atau pakai untuk side-effect yang eksplisit.",
            kind="heuristic",
        ))
    return findings


def _max_nesting(node, depth=0):
    worst = depth
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.With,
                              ast.AsyncWith, ast.Try, ast.ExceptHandler, ast.Match)):
            worst = max(worst, _max_nesting(child, depth + 1))
        else:
            worst = max(worst, _max_nesting(child, depth))
    return worst


def detect_excessive_nesting(tree, rel):
    findings = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            depth = _max_nesting(node)
            if depth > MAX_NESTING:
                findings.append(make_finding(
                    rel, node.lineno, "medium", "excessive-nesting",
                    f"'{node.name}' memiliki nesting depth {depth} (>{MAX_NESTING}).",
                    f"terdeteksi {depth} level blok bersarang.",
                    "Ekstrak blok dalam ke fungsi helper untuk menurunkan nesting.",
                    kind="heuristic",
                ))
    return findings


def detect_oversized_functions(tree, rel):
    findings = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            end = getattr(node, "end_lineno", node.lineno)
            length = end - node.lineno + 1
            if length > MAX_FUNCTION_LINES:
                findings.append(make_finding(
                    rel, node.lineno, "medium", "oversized-function",
                    f"Fungsi '{node.name}' terlalu besar ({length} baris > {MAX_FUNCTION_LINES}).",
                    f"line {node.lineno}-{end}.",
                    "Pecah fungsi menjadi beberapa fungsi kecil dengan satu tanggung jawab.",
                    kind="heuristic",
                ))
            if len(node.args.args) + len(node.args.posonlyargs) > MAX_PARAMS:
                findings.append(make_finding(
                    rel, node.lineno, "low", "too-many-params",
                    f"Fungsi '{node.name}' punya {len(node.args.args)} parameter (>{MAX_PARAMS}).",
                    f"line {node.lineno}.",
                    "Kelompokkan parameter ke objek/dataclass.",
                    kind="heuristic",
                ))
    return findings


def detect_exception_issues(tree, rel):
    findings = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Try):
            for handler in node.handlers:
                if handler.type is None:
                    findings.append(make_finding(
                        rel, handler.lineno, "high", "bare-except",
                        "Bare 'except:' menangkap semua exception termasuk sistem.",
                        f"line {handler.lineno}: except tanpa tipe.",
                        "Tangkap exception spesifik; hindari bare except.",
                        kind="confirmed",
                    ))
                elif isinstance(handler.type, ast.Name) and handler.type.id == "Exception":
                    # broad but explicit; check if body swallows
                    body_is_pass = len(handler.body) == 1 and isinstance(handler.body[0], ast.Pass)
                    if body_is_pass:
                        findings.append(make_finding(
                            rel, handler.lineno, "high", "swallowed-exception",
                            "'except Exception: pass' menelan error tanpa jejak.",
                            f"line {handler.lineno}: body hanya 'pass'.",
                            "Log error minimal atau propagasikan; jangan menelan exception.",
                            kind="confirmed",
                        ))
                    else:
                        findings.append(make_finding(
                            rel, handler.lineno, "low", "broad-except",
                            "'except Exception' terlalu luas; bisa menutup bug tak terduga.",
                            f"line {handler.lineno}.",
                            "Tangkap exception yang spesifik di Blok except.",
                            kind="heuristic",
                        ))
                body_pass = len(handler.body) == 1 and isinstance(handler.body[0], ast.Pass)
                if handler.type is not None and body_pass and not (isinstance(handler.type, ast.Name) and handler.type.id == "Exception"):
                    findings.append(make_finding(
                        rel, handler.lineno, "medium", "swallowed-exception",
                        "Exception ditangkap lalu di-'pass' tanpa penanganan.",
                        f"line {handler.lineno}: body hanya 'pass'.",
                        "Tambahkan logging atau penanganan yang bermakna.",
                        kind="confirmed",
                    ))
    return findings


def detect_resource_issues(tree, rel, source_lines=None):
    findings = []

    def walk(node, in_with):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.With, ast.AsyncWith)):
                walk(child, True)
                continue
            if isinstance(child, ast.Call):
                f = child.func
                name = ""
                if isinstance(f, ast.Name):
                    name = f.id
                elif isinstance(f, ast.Attribute):
                    name = f.attr
                if name == "open" and not in_with:
                    findings.append(make_finding(
                        rel, child.lineno, "medium", "resource-management",
                        "Pemanggilan open() di luar context manager.",
                        f"line {child.lineno}: open(...) tidak berada dalam 'with'.",
                        "Gunakan 'with open(...) as f:' agar berkas tertutup otomatis.",
                        kind="heuristic",
                    ))
            walk(child, in_with)

    walk(tree, False)
    return findings


def detect_long_lines(rel, source):
    findings = []
    for i, line in enumerate(source.splitlines(), 1):
        if len(line) > MAX_LINE_LENGTH:
            findings.append(make_finding(
                rel, i, "info", "long-line",
                f"Baris {i} panjangnya {len(line)} (> {MAX_LINE_LENGTH}).",
                line.strip()[:80],
                "Pecah baris agar mudah dibaca.",
                kind="heuristic",
            ))
    return findings


def analyze_source(source, rel):
    try:
        tree = ast.parse(source, filename=rel)
    except SyntaxError as exc:
        return [make_finding(rel, exc.lineno or 0, "high", "syntax-error",
                            f"Sintaks tidak valid: {exc.msg}", f"line {exc.lineno}",
                            "Perbaiki sintaks.", kind="confirmed")]
    findings = []
    findings += detect_unused_imports(tree, rel)
    findings += detect_excessive_nesting(tree, rel)
    findings += detect_oversized_functions(tree, rel)
    findings += detect_exception_issues(tree, rel)
    findings += detect_resource_issues(tree, rel)
    findings += detect_long_lines(rel, source)
    return findings


def analyze_file(path):
    p = Path(path)
    rel = p.name
    source = p.read_text(encoding="utf-8", errors="replace")
    findings = analyze_source(source, rel)
    for f in findings:
        f["file"] = str(p)
    return findings


def analyze_path(path):
    p = Path(path)
    if p.is_file():
        return analyze_file(p)
    all_findings = []
    for dirpath, dirnames, filenames in os.walk(p):
        dirnames[:] = [d for d in dirnames if d not in {"__pycache__", ".git", ".venv", "venv", "node_modules"}]
        for fname in sorted(filenames):
            if fname.endswith(".py"):
                all_findings += analyze_file(Path(dirpath) / fname)
    return all_findings


def build_parser():
    p = argparse.ArgumentParser(prog="static_analyzer", description="AST-based static quality analysis.")
    p.add_argument("path")
    p.add_argument("--json", action="store_true")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    findings = analyze_path(args.path)
    if args.json:
        print(json.dumps(findings, indent=2))
    else:
        for f in findings:
            print(f"[{f['severity'].upper():<8}] ({f['kind']:<9}) {f['file']}:{f['line']} {f['category']}")
            print(f"    {f['explanation']}")
            print(f"    evidence: {f['evidence']}")
            print(f"    fix: {f['correction']}")
        print(f"total findings: {len(findings)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
