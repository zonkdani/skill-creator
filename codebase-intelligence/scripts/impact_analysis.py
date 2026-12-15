#!/usr/bin/env python3
"""Change impact analysis and related-test discovery.

Given a set of changed files, compute the blast radius (transitive
dependents), locate related tests, and rank affected components.
Never executes analyzed code.

CLI:
    python3 impact_analysis.py <root> <changed-file> [<changed-file> ...]
        [--index-file PATH] [--json]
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


def _module_stem(rel: str) -> str:
    parts = rel.replace(os.sep, "/").split("/")
    base = parts[-1]
    if base.endswith(".py"):
        base = base[:-3]
    if base == "__init__":
        base = parts[-2] if len(parts) > 1 else base
    return base


def find_related_tests(index: dict, target_rel: str) -> list:
    """Find test files related to a target module.

    A test is related if it imports the target module or its file name
    matches test_<stem> or <stem>_test patterns.
    """
    stem = _module_stem(target_rel)
    target_module = target_rel[:-3] if target_rel.endswith(".py") else target_rel
    target_module = target_module.replace("/", ".")
    related = []
    for rel, entry in index.get("files", {}).items():
        if not entry.get("is_test"):
            continue
        # name-based match
        base = rel.replace(os.sep, "/").split("/")[-1][:-3]
        name_match = base in (f"test_{stem}", f"{stem}_test", f"test_{stem}s")
        # import-based match
        import_match = False
        for imp in entry.get("imports", []):
            mod = imp.get("module", "")
            if mod == target_module or mod.endswith("." + stem) or mod == stem:
                import_match = True
                break
        if name_match or import_match:
            related.append(rel)
    return sorted(related)


def analyze_impact(index: dict, root, changed_files: list) -> dict:
    root = Path(root)
    graph = dg.build_graph(index, root)
    rev = dg.reverse_dependencies(graph)

    changed = []
    for cf in changed_files:
        rel = Path(cf).as_posix()
        if rel not in index.get("files", {}):
            # try relative to root
            candidate = (root / cf).resolve().relative_to(root.resolve()).as_posix() if (root / cf).is_file() else rel
            rel = candidate if candidate in index.get("files", {}) else rel
        changed.append(rel)

    per_file = {}
    all_affected = set()
    all_tests = set()
    for rel in changed:
        dependents = dg.transitive_dependents(rel, rev) if rel in rev else []
        deps = dg.transitive_dependencies(rel, graph) if rel in graph["edges"] else []
        tests = find_related_tests(index, rel) if rel in index.get("files", {}) else []
        per_file[rel] = {
            "direct_dependents": rev.get(rel, []),
            "transitive_dependents": dependents,
            "transitive_dependencies": deps,
            "related_tests": tests,
            "blast_radius": len(dependents),
        }
        all_affected.update(dependents)
        all_tests.update(tests)

    ranked = sorted(
        per_file.items(),
        key=lambda kv: (kv[1]["blast_radius"], len(kv[1]["related_tests"])),
        reverse=True,
    )
    return {
        "changed_files": changed,
        "per_file": per_file,
        "affected_files": sorted(all_affected),
        "related_tests": sorted(all_tests),
        "ranked": [rel for rel, _ in ranked],
    }


def format_human(report: dict) -> str:
    lines = []
    lines.append(f"changed files: {len(report['changed_files'])}")
    for rel in report["changed_files"]:
        info = report["per_file"].get(rel, {})
        lines.append(f"  - {rel} (blast radius={info.get('blast_radius', 0)})")
        for d in info.get("direct_dependents", []):
            lines.append(f"      direct dependent: {d}")
        for t in info.get("related_tests", []):
            lines.append(f"      related test: {t}")
    lines.append(f"total affected files: {len(report['affected_files'])}")
    lines.append(f"related tests: {len(report['related_tests'])}")
    lines.append("priority order: " + ", ".join(report["ranked"]))
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="impact_analysis",
        description="Compute change impact and discover related tests.",
    )
    p.add_argument("root", help="Repository root directory")
    p.add_argument("changed", nargs="+", help="Changed file paths (relative to root)")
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
    report = analyze_impact(index, root, args.changed)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(format_human(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
