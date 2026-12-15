#!/usr/bin/env python3
"""Static codebase indexer for the codebase-intelligence skill.

Discovers repository structure and builds a deterministic JSON index of
Python source files using AST parsing. Never executes analyzed code.

CLI:
    python3 indexer.py index <root> [--index-file PATH] [--no-incremental]
    python3 indexer.py search <root> <query> [--index-file PATH]
    python3 indexer.py report <root> [--index-file PATH] [--json]
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import sys
import time
from pathlib import Path

INDEX_VERSION = 1
INDEX_FILENAME = ".codebase_index.json"
# Files larger than this are reported as skipped instead of being read and
# parsed. 1 MiB is far above normal hand-written Python modules while still
# bounding memory/time on generated or vendored monsters.
MAX_FILE_SIZE_BYTES = 1024 * 1024

IGNORE_DIRS = {
    ".git", "__pycache__", "node_modules", ".venv", "venv", "env",
    ".tox", ".mypy_cache", ".pytest_cache", ".ruff_cache", "dist", "build",
    ".idea", ".vscode", "target", "vendor", ".hg", ".svn", "site-packages",
    ".eggs", "cover", ".nox",
}

IGNORE_FILES = {".DS_Store", "Thumbs.db"}

TEST_DIR_NAMES = {"tests", "test"}
TEST_FILE_PREFIXES = ("test_",)
TEST_FILE_SUFFIXES = ("_test.py",)


def hash_bytes(data: bytes) -> str:
    """Return the SHA-256 hex digest of raw bytes."""
    return hashlib.sha256(data).hexdigest()


def hash_file(path: Path) -> str:
    """Return the SHA-256 hex digest of a file's contents."""
    return hash_bytes(path.read_bytes())


def is_python_file(path: Path) -> bool:
    return path.suffix == ".py"


def is_test_file(relpath: str) -> bool:
    """Heuristic: a Python file is a test file if it lives under a test dir or
    its basename starts with test_ / ends with _test."""
    parts = relpath.replace(os.sep, "/").split("/")
    if any(p in TEST_DIR_NAMES for p in parts[:-1]):
        return True
    base = parts[-1]
    return base.startswith(TEST_FILE_PREFIXES) or base.endswith(TEST_FILE_SUFFIXES)


def should_ignore(relpath: str) -> bool:
    parts = relpath.replace(os.sep, "/").split("/")
    if any(p in IGNORE_DIRS for p in parts[:-1]):
        return True
    return parts[-1] in IGNORE_FILES


def _collect_symbols(node, prefix: str, in_class: bool, symbols: list) -> None:
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.ClassDef):
            qname = prefix + child.name
            symbols.append({
                "name": qname,
                "short": child.name,
                "kind": "class",
                "line": child.lineno,
                "end_line": getattr(child, "end_lineno", child.lineno),
                "parent": prefix.rstrip(".") or None,
            })
            _collect_symbols(child, qname + ".", True, symbols)
        elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            qname = prefix + child.name
            kind = "method" if in_class else "function"
            symbols.append({
                "name": qname,
                "short": child.name,
                "kind": kind,
                "line": child.lineno,
                "end_line": getattr(child, "end_lineno", child.lineno),
                "parent": prefix.rstrip(".") or None,
                "async": isinstance(child, ast.AsyncFunctionDef),
            })
            _collect_symbols(child, qname + ".", False, symbols)


def _collect_imports(tree: ast.AST) -> list:
    imports = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append({
                    "module": alias.name,
                    "names": [alias.asname or alias.name],
                    "level": 0,
                    "line": node.lineno,
                })
        elif isinstance(node, ast.ImportFrom):
            imports.append({
                "module": node.module or "",
                "names": [a.name for a in node.names],
                "level": node.level or 0,
                "line": node.lineno,
            })
    return imports


def parse_python_source(source: str, filename: str = "<unknown>") -> dict:
    """Parse Python source with ast and return symbols + imports.

    Malformed source returns an entry with an 'error' key instead of raising.
    """
    result = {"symbols": [], "imports": [], "error": None}
    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError as exc:
        result["error"] = f"SyntaxError: {exc.msg} (line {exc.lineno})"
        return result
    _collect_symbols(tree, "", False, result["symbols"])
    result["imports"] = _collect_imports(tree)
    return result


def _skipped_entry(root: Path, path: Path, size: int, max_file_size: int) -> dict:
    rel = path.relative_to(root).as_posix()
    return {
        "path": rel,
        "hash": None,
        "size": size,
        "is_test": is_test_file(rel),
        "skipped": True,
        "skip_reason": f"file size {size} bytes exceeds limit {max_file_size} bytes",
        "parse_error": f"Skipped: file size {size} bytes exceeds limit {max_file_size} bytes",
        "symbols": [],
        "imports": [],
    }


def index_single_file(root: Path, path: Path, max_file_size: int = MAX_FILE_SIZE_BYTES) -> dict:
    if max_file_size <= 0:
        raise ValueError("max_file_size must be positive")
    rel = path.relative_to(root).as_posix()
    size = path.stat().st_size
    if size > max_file_size:
        return _skipped_entry(root, path, size, max_file_size)
    raw = path.read_bytes()
    # Re-check after reading in case the file grew between stat and read.
    if len(raw) > max_file_size:
        return _skipped_entry(root, path, len(raw), max_file_size)
    entry = {
        "path": rel,
        "hash": hash_bytes(raw),
        "size": len(raw),
        "is_test": is_test_file(rel),
        "skipped": False,
        "parse_error": None,
        "symbols": [],
        "imports": [],
    }
    try:
        source = raw.decode("utf-8")
    except UnicodeDecodeError:
        entry["parse_error"] = "UnicodeDecodeError: not valid UTF-8"
        return entry
    parsed = parse_python_source(source, filename=str(path))
    entry["symbols"] = parsed["symbols"]
    entry["imports"] = parsed["imports"]
    entry["parse_error"] = parsed["error"]
    return entry


def iter_source_files(root: Path):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORE_DIRS)
        for fname in sorted(filenames):
            if fname in IGNORE_FILES:
                continue
            full = Path(dirpath) / fname
            rel = full.relative_to(root).as_posix()
            if not is_python_file(full):
                continue
            if should_ignore(rel):
                continue
            yield full


def load_index(index_file: Path) -> dict:
    if not index_file.is_file():
        return {}
    try:
        with open(index_file, encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict) and data.get("version") == INDEX_VERSION:
            return data
    except (json.JSONDecodeError, OSError, UnicodeDecodeError):
        pass
    return {}


def save_index(index: dict, index_file: Path) -> None:
    index_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = index_file.with_suffix(index_file.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(index, fh, indent=2, sort_keys=True)
    os.replace(tmp, index_file)


def index_repository(root, index_file=None, incremental: bool = True,
                     max_file_size: int = MAX_FILE_SIZE_BYTES) -> dict:
    """Build (or incrementally update) the index for a repository root.

    Incremental mode reuses the previous hash/symbol data for files whose
    content hash is unchanged.
    """
    if max_file_size <= 0:
        raise ValueError("max_file_size must be positive")
    root = Path(root).resolve()
    if index_file is None:
        index_file = root / INDEX_FILENAME
    else:
        index_file = Path(index_file)

    previous = load_index(index_file) if incremental else {}
    prev_files = previous.get("files", {}) if previous else {}

    files = {}
    for path in iter_source_files(root):
        rel = path.relative_to(root).as_posix()
        try:
            size = path.stat().st_size
        except OSError:
            continue
        if size > max_file_size:
            # Never read/hash oversized files; report them as skipped.
            files[rel] = _skipped_entry(root, path, size, max_file_size)
            continue
        try:
            current_hash = hash_file(path)
        except OSError:
            continue
        old = prev_files.get(rel)
        if incremental and old and old.get("hash") == current_hash and not old.get("skipped"):
            files[rel] = old
        else:
            files[rel] = index_single_file(root, path, max_file_size=max_file_size)

    index = {
        "version": INDEX_VERSION,
        "root": str(root),
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "file_count": len(files),
        "skipped_count": sum(1 for e in files.values() if e.get("skipped")),
        "max_file_size": max_file_size,
        "files": files,
    }
    save_index(index, index_file)
    return index


def search_symbols(index: dict, query: str) -> list:
    """Cross-file symbol search. Case-insensitive substring match on name."""
    q = query.lower()
    matches = []
    for rel, entry in sorted(index.get("files", {}).items()):
        for sym in entry.get("symbols", []):
            if q in sym["name"].lower() or q in sym.get("short", "").lower():
                matches.append({
                    "file": rel,
                    "line": sym["line"],
                    "kind": sym["kind"],
                    "name": sym["name"],
                })
    return matches


def search_paths(index: dict, query: str) -> list:
    q = query.lower()
    return sorted(
        rel for rel in index.get("files", {}) if q in rel.lower()
    )


def summarize(index: dict) -> str:
    files = index.get("files", {})
    tests = sum(1 for e in files.values() if e.get("is_test"))
    skipped = sum(1 for e in files.values() if e.get("skipped"))
    errors = sum(1 for e in files.values() if e.get("parse_error") and not e.get("skipped"))
    symbols = sum(len(e.get("symbols", [])) for e in files.values())
    lines = [
        f"root: {index.get('root')}",
        f"files indexed: {index.get('file_count')} (tests: {tests}, skipped oversized: {skipped}, parse errors: {errors})",
        f"symbols: {symbols}",
        f"generated: {index.get('generated_at')}",
    ]
    return "\n".join(lines)


def _cmd_index(args) -> int:
    root = Path(args.root)
    if not root.is_dir():
        print(f"error: '{root}' is not a directory", file=sys.stderr)
        return 2
    if args.max_file_size <= 0:
        print("error: --max-file-size must be positive", file=sys.stderr)
        return 2
    index = index_repository(root, index_file=args.index_file,
                             incremental=not args.no_incremental,
                             max_file_size=args.max_file_size)
    if args.json:
        print(json.dumps(index, indent=2, sort_keys=True))
    else:
        print(summarize(index))
        print(f"index written to {Path(args.index_file) if args.index_file else root / INDEX_FILENAME}")
    return 0


def _cmd_search(args) -> int:
    root = Path(args.root)
    index_file = Path(args.index_file) if args.index_file else root / INDEX_FILENAME
    index = load_index(index_file)
    if not index:
        index = index_repository(root, index_file=index_file)
    sym = search_symbols(index, args.query)
    paths = search_paths(index, args.query)
    report = {"query": args.query, "symbols": sym, "paths": paths}
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"symbol matches for '{args.query}': {len(sym)}")
        for m in sym:
            print(f"  {m['file']}:{m['line']}  {m['kind']:<8} {m['name']}")
        print(f"path matches: {len(paths)}")
        for p in paths:
            print(f"  {p}")
    return 0


def _cmd_report(args) -> int:
    root = Path(args.root)
    index_file = Path(args.index_file) if args.index_file else root / INDEX_FILENAME
    index = load_index(index_file)
    if not index:
        index = index_repository(root, index_file=index_file)
    if args.json:
        print(json.dumps(index, indent=2, sort_keys=True))
    else:
        print(summarize(index))
        print("\nper-file summary:")
        for rel in sorted(index.get("files", {})):
            e = index["files"][rel]
            flag = " (test)" if e.get("is_test") else ""
            err = f" SKIPPED:{e.get('skip_reason')}" if e.get("skipped") else (
                f" ERROR:{e['parse_error']}" if e.get("parse_error") else "")
            print(f"  {rel}{flag}  symbols={len(e.get('symbols', []))} imports={len(e.get('imports', []))}{err}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="indexer",
        description="Static codebase indexer (AST-based, never executes analyzed code).",
    )
    sub = p.add_subparsers(dest="command", required=True)

    pi = sub.add_parser("index", help="Build or update the index for a repository.")
    pi.add_argument("root", help="Repository root directory")
    pi.add_argument("--index-file", default=None, help="Path to the index JSON file")
    pi.add_argument("--no-incremental", action="store_true", help="Rebuild from scratch")
    pi.add_argument("--max-file-size", type=int, default=MAX_FILE_SIZE_BYTES,
                    help="Skip (and report) files larger than this many bytes "
                         f"(default: {MAX_FILE_SIZE_BYTES})")
    pi.add_argument("--json", action="store_true", help="Emit full index as JSON")
    pi.set_defaults(func=_cmd_index)

    ps = sub.add_parser("search", help="Search symbols and paths across the index.")
    ps.add_argument("root", help="Repository root directory")
    ps.add_argument("query", help="Search query (case-insensitive)")
    ps.add_argument("--index-file", default=None)
    ps.add_argument("--json", action="store_true")
    ps.set_defaults(func=_cmd_search)

    pr = sub.add_parser("report", help="Print a human-readable or JSON report.")
    pr.add_argument("root", help="Repository root directory")
    pr.add_argument("--index-file", default=None)
    pr.add_argument("--json", action="store_true")
    pr.set_defaults(func=_cmd_report)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
