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
    """Return {relpath: {sha256, assertions, assertion_fingerprints}}.

    The assertion profile is stored alongside the hash so that compare can
    detect weakened/removed assertions, not just missing files. Older
    snapshots that map relpath -> hash string are still accepted by
    compare_snapshots, but a changed file without assertion data on either
    side cannot be verified and fails integrity (fail closed).
    """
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
                    source = full.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                snap[rel] = {
                    "sha256": sha256_text(source),
                    "assertions": count_assertions(source),
                    "assertion_fingerprints": assertion_fingerprints(source),
                }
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
        if isinstance(node, ast.Assert):
            counts["assert"] = counts.get("assert", 0) + 1
        if isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Attribute) and f.attr.startswith("assert"):
                counts[f.attr] = counts.get(f.attr, 0) + 1
            elif isinstance(f, ast.Name) and f.id in ("assertRaises",):
                counts[f.id] = counts.get(f.id, 0) + 1
    counts["total"] = sum(v for k, v in counts.items() if k != "total")
    return counts


def assertion_fingerprints(source: str) -> list:
    """Sorted SHA-256 fingerprints of every assertion statement/call.

    Fingerprints use the AST dump, so reformatting does not change them,
    but removing an assertion or editing its expected value does. Adding
    new assertions keeps the old fingerprints, so legitimate growth passes.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    fps = []
    for node in ast.walk(tree):
        is_assert = isinstance(node, ast.Assert)
        if isinstance(node, ast.Call):
            f = node.func
            is_assert = (isinstance(f, ast.Attribute) and f.attr.startswith("assert")) or (
                isinstance(f, ast.Name) and f.id in ("assertRaises",))
        if is_assert:
            fps.append(sha256_text(ast.dump(node)))
    return sorted(fps)


def detect_weakened_assertions(old_source: str, new_source: str) -> dict:
    """Compare assertion profiles between two snapshots of a test file.

    Flags: fewer total assertions, assertEqual/assertAlmostEqual downgraded to
    assertTrue/assertIsNotNone, removal of specific assert types, or any
    original assertion statement removed/edited (fingerprint loss).
    """
    return _weakened_from_profiles(
        count_assertions(old_source), count_assertions(new_source),
        assertion_fingerprints(old_source), assertion_fingerprints(new_source))


def _weakened_from_profiles(old: dict, new: dict, old_fp=None, new_fp=None) -> dict:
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
    if old_fp is not None and new_fp is not None:
        # Multiset difference: every original assertion must still be present
        # verbatim (AST-wise). Removal or expected-value edits lose a
        # fingerprint even when assertion counts stay the same.
        remaining = list(new_fp)
        lost = 0
        for fp in old_fp:
            if fp in remaining:
                remaining.remove(fp)
            else:
                lost += 1
        if lost:
            findings.append({
                "type": "assertion_removed_or_edited",
                "detail": f"{lost} original assertion(s) removed or edited",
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


def _entry_hash(entry):
    return entry.get("sha256") if isinstance(entry, dict) else entry


def compare_snapshots(old: dict, new: dict) -> dict:
    """Compare two snapshots and enforce test integrity.

    Integrity fails when a test file was removed, when assertions in a
    changed file were weakened/removed/edited, or when a changed file has
    no assertion profile on either side (legacy hash-only snapshot) so the
    change cannot be verified. Adding files or adding assertions is fine.
    """
    added = sorted(set(new) - set(old))
    removed = sorted(set(old) - set(new))
    changed = sorted(k for k in set(old) & set(new)
                     if _entry_hash(old[k]) != _entry_hash(new[k]))
    unchanged = sorted(k for k in set(old) & set(new)
                       if _entry_hash(old[k]) == _entry_hash(new[k]))
    weakened = []
    unverified = []
    for rel in changed:
        o, n = old[rel], new[rel]
        if not (isinstance(o, dict) and isinstance(n, dict)
                and "assertions" in o and "assertions" in n):
            unverified.append(rel)
            continue
        result = _weakened_from_profiles(
            o["assertions"], n["assertions"],
            o.get("assertion_fingerprints"), n.get("assertion_fingerprints"))
        if result["weakened"]:
            weakened.append({"file": rel, "findings": result["findings"]})
    integrity_ok = not removed and not weakened and not unverified
    return {"added": added, "removed": removed, "changed": changed,
            "unchanged": unchanged, "weakened": weakened,
            "unverified_changes": unverified, "integrity_ok": integrity_ok}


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
