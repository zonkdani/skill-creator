#!/usr/bin/env python3
"""Test integrity verification for TDD.

- SHA-256 hashing of test files (snapshot integrity).
- Detection of missing and skipped tests.
- Detection of weakened assertions between two snapshots.

CLI:
    python3 test_integrity.py hash <test-file>...
    python3 test_integrity.py snapshot <root> [--out FILE]
    python3 test_integrity.py compare <old.json> <new.json> [--json]
    python3 test_integrity.py skipped <test-file>
    python3 test_integrity.py missing <root> <module>
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

SKIP_DECORATORS = {"skip", "skipIf", "skipUnless", "skipTest", "expectedFailure"}


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def hash_file(path) -> str:
    return sha256_text(Path(path).read_text(encoding="utf-8", errors="replace"))


def snapshot_test_files(root) -> dict:
    """Return {relpath: sha256} for every test file under root."""
    root = Path(root)
    snap = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in {"__pycache__", ".git", ".venv", "venv", "node_modules"}]
        for fname in sorted(filenames):
            if fname.endswith(".py") and (fname.startswith("test_") or fname.endswith("_test.py")
                                          or "tests" in Path(dirpath).parts or "test" in Path(dirpath).parts):
                full = Path(dirpath) / fname
                rel = full.relative_to(root).as_posix()
                try:
                    snap[rel] = hash_file(full)
                except OSError:
                    continue
    return snap


def detect_skipped_tests(source: str) -> dict:
    """Count skip decorators and explicit skips in a test source."""
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return {"parse_error": str(exc), "skip_decorators": 0, "explicit_skips": 0, "details": []}
    decorators = 0
    explicit = 0
    details = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            for dec in node.decorator_list:
                name = ""
                if isinstance(dec, ast.Call):
                    f = dec.func
                    if isinstance(f, ast.Attribute):
                        name = f.attr
                    elif isinstance(f, ast.Name):
                        name = f.id
                elif isinstance(dec, ast.Attribute):
                    name = dec.attr
                elif isinstance(dec, ast.Name):
                    name = dec.id
                if name in SKIP_DECORATORS:
                    decorators += 1
                    details.append(f"line {node.lineno}: @{name} on {node.name}")
        if isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Attribute) and f.attr == "skipTest":
                explicit += 1
                details.append(f"line {node.lineno}: self.skipTest(...)")
    return {"skip_decorators": decorators, "explicit_skips": explicit, "details": details}


def count_assertions(source: str) -> dict:
    """Count assert* calls by type in a test source."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {}
    counts = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Attribute) and f.attr.startswith("assert"):
                counts[f.attr] = counts.get(f.attr, 0) + 1
            elif isinstance(f, ast.Name) and f.id in ("assertRaises",):
                counts[f.id] = counts.get(f.id, 0) + 1
    counts["total"] = sum(v for k, v in counts.items() if k != "total")
    return counts


def detect_weakened_assertions(old_source: str, new_source: str) -> dict:
    """Compare assertion profiles between two snapshots of a test file.

    Flags: fewer total assertions, assertEqual/assertAlmostEqual downgraded to
    assertTrue/assertIsNotNone, or removal of specific assert types.
    """
    old = count_assertions(old_source)
    new = count_assertions(new_source)
    findings = []
    strong = {"assertEqual", "assertAlmostEqual", "assertRaises", "assertDictEqual",
              "assertListEqual", "assertTupleEqual", "assertSetEqual", "assertIn"}
    weak = {"assertTrue", "assertIsNotNone", "assertIsNone"}
    if new.get("total", 0) < old.get("total", 0):
        findings.append({
            "type": "fewer_assertions",
            "detail": f"total assertions {old.get('total', 0)} -> {new.get('total', 0)}",
        })
    for a in strong:
        if old.get(a, 0) > new.get(a, 0):
            findings.append({
                "type": "downgraded_or_removed_assert",
                "detail": f"{a}: {old.get(a, 0)} -> {new.get(a, 0)}",
            })
    for a in weak:
        if new.get(a, 0) > old.get(a, 0) and old.get("total", 0) > 0:
            findings.append({
                "type": "weaker_assert_added",
                "detail": f"{a} increased {old.get(a, 0)} -> {new.get(a, 0)}",
            })
    return {"old": old, "new": new, "weakened": bool(findings), "findings": findings}


def detect_missing_tests(root, module_name: str) -> dict:
    """Check whether any test file appears to cover a module name."""
    root = Path(root)
    stem = module_name.rsplit(".", 1)[-1]
    if stem.endswith(".py"):
        stem = stem[:-3]
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in {"__pycache__", ".git", ".venv", "venv"}]
        for fname in filenames:
            if fname.endswith(".py") and (fname.startswith("test_") or fname.endswith("_test.py")):
                rel = (Path(dirpath) / fname).relative_to(root).as_posix()
                if stem in fname or stem in rel:
                    found.append(rel)
    return {"module": module_name, "missing": len(found) == 0, "test_files": sorted(found)}


def compare_snapshots(old: dict, new: dict) -> dict:
    """Compare two {relpath: sha256} snapshots."""
    added = sorted(set(new) - set(old))
    removed = sorted(set(old) - set(new))
    changed = sorted(k for k in set(old) & set(new) if old[k] != new[k])
    unchanged = sorted(k for k in set(old) & set(new) if old[k] == new[k])
    return {"added": added, "removed": removed, "changed": changed,
            "unchanged": unchanged, "integrity_ok": len(removed) == 0}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="test_integrity", description="Verify test file integrity.")
    sub = p.add_subparsers(dest="command", required=True)
    ph = sub.add_parser("hash", help="Print SHA-256 of test files.")
    ph.add_argument("files", nargs="+")
    ph.add_argument("--json", action="store_true")
    ps = sub.add_parser("snapshot", help="Snapshot test files under root.")
    ps.add_argument("root")
    ps.add_argument("--out", default=None)
    ps.add_argument("--json", action="store_true")
    pc = sub.add_parser("compare", help="Compare two snapshots.")
    pc.add_argument("old")
    pc.add_argument("new")
    pc.add_argument("--json", action="store_true")
    pk = sub.add_parser("skipped", help="Detect skipped tests in a file.")
    pk.add_argument("test_file")
    pk.add_argument("--json", action="store_true")
    pm = sub.add_parser("missing", help="Detect missing tests for a module.")
    pm.add_argument("root")
    pm.add_argument("module")
    pm.add_argument("--json", action="store_true")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "hash":
        data = {str(Path(f)): hash_file(f) for f in args.files}
        print(json.dumps(data, indent=2) if args.json else "\n".join(f"{v}  {k}" for k, v in data.items()))
        return 0
    if args.command == "snapshot":
        snap = snapshot_test_files(args.root)
        if args.out:
            Path(args.out).write_text(json.dumps(snap, indent=2, sort_keys=True), encoding="utf-8")
        print(json.dumps(snap, indent=2) if args.json else f"snapshotted {len(snap)} test files")
        return 0
    if args.command == "compare":
        old = json.loads(Path(args.old).read_text(encoding="utf-8"))
        new = json.loads(Path(args.new).read_text(encoding="utf-8"))
        result = compare_snapshots(old, new)
        print(json.dumps(result, indent=2) if args.json else json.dumps(result, indent=2))
        return 0 if result["integrity_ok"] else 1
    if args.command == "skipped":
        src = Path(args.test_file).read_text(encoding="utf-8", errors="replace")
        result = detect_skipped_tests(src)
        print(json.dumps(result, indent=2) if args.json else json.dumps(result, indent=2))
        return 0
    if args.command == "missing":
        result = detect_missing_tests(args.root, args.module)
        print(json.dumps(result, indent=2) if args.json else json.dumps(result, indent=2))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
