#!/usr/bin/env python3
"""Dependency graph construction for the codebase-intelligence skill.

Resolves Python imports between indexed files, builds a directed graph,
tracks reverse dependencies and detects circular dependencies.
Never executes analyzed code.

CLI:
    python3 dependency_graph.py build <root> [--index-file PATH] [--json]
    python3 dependency_graph.py cycles <root> [--index-file PATH] [--json]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import indexer  # noqa: E402


def _module_to_relpath(base_dir_parts: list, module: str) -> str:
    parts = list(base_dir_parts)
    if module:
        parts.extend(module.split("."))
    return "/".join(parts)


def _candidate_modules(imp: dict) -> list:
    """Candidate dotted module paths for an import record.

    Covers both `import a.b` / `from a.b import c` (module itself) and
    `from a import b` where `b` is a submodule (module + '.' + name).
    """
    module = imp.get("module", "")
    names = imp.get("names", [])
    candidates = []
    if module:
        candidates.append(module)
        for n in names:
            if n and n != "*":
                candidates.append(module + "." + n)
    elif names:
        for n in names:
            if n and n != "*":
                candidates.append(n)
    return candidates


def _resolve_candidate(from_parts: list, level: int, dotted: str, root: Path) -> str | None:
    if level > 0:
        up = level - 1
        if up > len(from_parts):
            return None
        base = from_parts[: len(from_parts) - up]
    else:
        base = []
    candidate = _module_to_relpath(base, dotted)
    for suffix in (".py", "/" + "__init__.py"):
        if (root / (candidate + suffix)).is_file():
            return candidate + suffix
    return None


def resolve_imports(from_rel: str, imp: dict, root: Path) -> list:
    """Resolve an import record to all matching repo-relative file paths."""
    from_parts = from_rel.split("/")[:-1]
    level = imp.get("level", 0)
    resolved = []
    for dotted in _candidate_modules(imp):
        r = _resolve_candidate(from_parts, level, dotted, root)
        if r:
            resolved.append(r)
    return sorted(set(resolved))


def resolve_import(from_rel: str, imp: dict, root: Path) -> str | None:
    """Resolve an import record to the first matching repo-relative path."""
    resolved = resolve_imports(from_rel, imp, root)
    return resolved[0] if resolved else None


def build_graph(index: dict, root: Path) -> dict:
    """Build adjacency: file -> list of files it imports (resolved)."""
    root = Path(root)
    files = index.get("files", {})
    edges = {}
    unresolved = {}
    for rel in sorted(files):
        deps = []
        unres = []
        for imp in files[rel].get("imports", []):
            for target in resolve_imports(rel, imp, root):
                if target in files and target != rel:
                    deps.append(target)
            if not resolve_imports(rel, imp, root) and imp.get("level", 0) == 0 and imp.get("module"):
                first = imp["module"].split(".")[0]
                if not _is_stdlib(first):
                    unres.append(imp["module"])
        edges[rel] = sorted(set(deps))
        if unres:
            unresolved[rel] = sorted(set(unres))
    return {"nodes": sorted(files), "edges": edges, "external": unresolved}


_STDLIB_TOP = {
    "abc", "argparse", "ast", "asyncio", "base64", "collections", "concurrent",
    "configparser", "contextlib", "copy", "csv", "dataclasses", "datetime",
    "decimal", "difflib", "enum", "functools", "gc", "glob", "gzip", "hashlib",
    "heapq", "hmac", "html", "http", "importlib", "inspect", "io", "itertools",
    "json", "logging", "math", "multiprocessing", "operator", "os", "pathlib",
    "pickle", "platform", "pprint", "queue", "random", "re", "secrets", "shutil",
    "signal", "socket", "sqlite3", "stat", "statistics", "string", "struct",
    "subprocess", "sys", "tempfile", "textwrap", "threading", "time", "traceback",
    "types", "typing", "unicodedata", "unittest", "urllib", "uuid", "warnings",
    "weakref", "xml", "zipfile", "zoneinfo",
}


def _is_stdlib(module_first: str) -> bool:
    return module_first in _STDLIB_TOP


def reverse_dependencies(graph: dict) -> dict:
    rev = {node: [] for node in graph["nodes"]}
    for src, deps in graph["edges"].items():
        for d in deps:
            if d in rev:
                rev[d].append(src)
    for k in rev:
        rev[k] = sorted(set(rev[k]))
    return rev


def find_cycles(graph: dict) -> list:
    """Return circular dependency groups using Tarjan's SCC algorithm.

    Only strongly connected components with more than one node (or a
    self-loop) are reported as cycles.
    """
    index_counter = [0]
    stack = []
    lowlink = {}
    index_of = {}
    on_stack = {}
    result = []

    def strongconnect(v):
        index_of[v] = index_counter[0]
        lowlink[v] = index_counter[0]
        index_counter[0] += 1
        stack.append(v)
        on_stack[v] = True
        for w in graph["edges"].get(v, []):
            if w not in index_of:
                strongconnect(w)
                lowlink[v] = min(lowlink[v], lowlink[w])
            elif on_stack.get(w):
                lowlink[v] = min(lowlink[v], index_of[w])
        if lowlink[v] == index_of[v]:
            comp = []
            while True:
                w = stack.pop()
                on_stack[w] = False
                comp.append(w)
                if w == v:
                    break
            if len(comp) > 1:
                result.append(sorted(comp))
            elif len(comp) == 1 and v in graph["edges"].get(v, []):
                result.append(sorted(comp))

    for v in graph["nodes"]:
        if v not in index_of:
            strongconnect(v)
    return sorted(result)


def transitive_dependents(start: str, rev: dict) -> list:
    """All files that (transitively) depend on `start`."""
    seen = set()
    stack = [start]
    while stack:
        cur = stack.pop()
        for dep in rev.get(cur, []):
            if dep not in seen:
                seen.add(dep)
                stack.append(dep)
    seen.discard(start)
    return sorted(seen)


def transitive_dependencies(start: str, graph: dict) -> list:
    """All files that `start` (transitively) depends on."""
    seen = set()
    stack = [start]
    while stack:
        cur = stack.pop()
        for dep in graph["edges"].get(cur, []):
            if dep not in seen:
                seen.add(dep)
                stack.append(dep)
    seen.discard(start)
    return sorted(seen)


def analyze(root, index_file=None) -> dict:
    root = Path(root)
    index_file = Path(index_file) if index_file else root / indexer.INDEX_FILENAME
    index = indexer.load_index(index_file)
    if not index:
        index = indexer.index_repository(root, index_file=index_file)
    graph = build_graph(index, root)
    rev = reverse_dependencies(graph)
    cycles = find_cycles(graph)
    return {"graph": graph, "reverse": rev, "cycles": cycles}


def _cmd_build(args) -> int:
    data = analyze(args.root, args.index_file)
    graph = data["graph"]
    if args.json:
        print(json.dumps(data, indent=2))
    else:
        print(f"nodes: {len(graph['nodes'])}")
        total_edges = sum(len(v) for v in graph["edges"].values())
        print(f"edges: {total_edges}")
        ext = sum(len(v) for v in graph["external"].values())
        print(f"external (non-stdlib) unresolved imports: {ext}")
        print(f"cycles: {len(data['cycles'])}")
        for c in data["cycles"]:
            print("  cycle: " + " -> ".join(c))
    return 0


def _cmd_cycles(args) -> int:
    data = analyze(args.root, args.index_file)
    cycles = data["cycles"]
    if args.json:
        print(json.dumps({"cycles": cycles}, indent=2))
    else:
        if not cycles:
            print("no circular dependencies detected")
        for c in cycles:
            print("cycle: " + " -> ".join(c) + " -> " + c[0])
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="dependency_graph",
        description="Build and analyze the Python import dependency graph.",
    )
    sub = p.add_subparsers(dest="command", required=True)
    pb = sub.add_parser("build", help="Build graph, reverse deps and cycles.")
    pb.add_argument("root")
    pb.add_argument("--index-file", default=None)
    pb.add_argument("--json", action="store_true")
    pb.set_defaults(func=_cmd_build)
    pc = sub.add_parser("cycles", help="List circular dependencies only.")
    pc.add_argument("root")
    pc.add_argument("--index-file", default=None)
    pc.add_argument("--json", action="store_true")
    pc.set_defaults(func=_cmd_cycles)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
