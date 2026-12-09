#!/usr/bin/env python3
"""Persistent registry of generated tools with version history, backups, and rollback."""

import argparse
import hashlib
import json
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tool_spec import SpecError, load_spec  # noqa: E402

DEFAULT_REGISTRY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "registry.json")
DEFAULT_BACKUP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "registry-backups")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_registry(path):
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return {"version": 1, "tools": {}}


def save_registry(path, registry):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(registry, fh, indent=2, sort_keys=True)
    os.replace(tmp, path)


def snapshot_backup(backup_dir, name, version, tool_path, spec_path):
    os.makedirs(backup_dir, exist_ok=True)
    dest_dir = os.path.join(backup_dir, name, "v%s" % version)
    os.makedirs(dest_dir, exist_ok=True)
    shutil.copy2(tool_path, os.path.join(dest_dir, os.path.basename(tool_path)))
    if spec_path and os.path.isfile(spec_path):
        shutil.copy2(spec_path, os.path.join(dest_dir, os.path.basename(spec_path)))
    return dest_dir


def cmd_register(args):
    registry = load_registry(args.registry)
    tool_path = os.path.abspath(args.tool)
    if not os.path.isfile(tool_path):
        print(f"error: tool file not found: {tool_path}", file=sys.stderr)
        return 2
    spec = load_spec(args.spec) if args.spec else None
    name = spec["name"] if spec else os.path.splitext(os.path.basename(tool_path))[0]
    entry = registry["tools"].get(name)
    version = (entry["versions"][-1]["version"] + 1) if entry else 1
    record = {
        "version": version,
        "path": tool_path,
        "sha256": sha256_file(tool_path),
        "spec": os.path.abspath(args.spec) if args.spec else None,
        "description": spec["description"] if spec else "",
        "language": spec.get("language", "python") if spec else "python",
        "tags": spec.get("tags", []) if spec else [],
        "registered_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    backup_dir = snapshot_backup(args.backup_dir, name, version, tool_path, args.spec)
    record["backup_dir"] = backup_dir
    if entry is None:
        registry["tools"][name] = {"current_version": version, "versions": [record]}
    else:
        entry["versions"].append(record)
        entry["current_version"] = version
    save_registry(args.registry, registry)
    print(json.dumps({"ok": True, "tool": name, "version": version, "sha256": record["sha256"][:16] + "..."}, indent=2))
    return 0


def cmd_list(args):
    registry = load_registry(args.registry)
    tools = registry.get("tools", {})
    if not tools:
        print("Registry is empty.")
        return 0
    for name, entry in sorted(tools.items()):
        latest = entry["versions"][-1]
        print(f"{name}  v{entry['current_version']}  ({len(entry['versions'])} version(s))  {latest.get('description', '')[:80]}")
    return 0


def cmd_show(args):
    registry = load_registry(args.registry)
    entry = registry.get("tools", {}).get(args.name)
    if not entry:
        print(f"error: tool '{args.name}' not in registry", file=sys.stderr)
        return 2
    print(json.dumps(entry, indent=2, sort_keys=True))
    return 0


def cmd_rollback(args):
    registry = load_registry(args.registry)
    entry = registry.get("tools", {}).get(args.name)
    if not entry:
        print(f"error: tool '{args.name}' not in registry", file=sys.stderr)
        return 2
    target = args.version or entry["current_version"] - 1
    record = next((v for v in entry["versions"] if v["version"] == target), None)
    if record is None:
        print(f"error: version {target} of '{args.name}' not found", file=sys.stderr)
        return 2
    backup_tool = os.path.join(record["backup_dir"], os.path.basename(record["path"]))
    if not os.path.isfile(backup_tool):
        print(f"error: backup file missing: {backup_tool}", file=sys.stderr)
        return 2
    shutil.copy2(backup_tool, record["path"])
    entry["current_version"] = target
    save_registry(args.registry, registry)
    print(json.dumps({"ok": True, "tool": args.name, "rolled_back_to": target,
                      "sha256": sha256_file(record["path"])[:16] + "..."}, indent=2))
    return 0


def cmd_verify(args):
    """Check every registered tool's current file against its stored sha256."""
    registry = load_registry(args.registry)
    problems = []
    checked = 0
    for name, entry in sorted(registry.get("tools", {}).items()):
        record = entry["versions"][entry["current_version"] - 1] if entry.get("versions") else None
        if not record:
            continue
        checked += 1
        path = record.get("path", "")
        if not os.path.isfile(path):
            problems.append({"tool": name, "version": record.get("version"), "status": "missing", "path": path})
        elif sha256_file(path) != record.get("sha256"):
            problems.append({"tool": name, "version": record.get("version"), "status": "changed", "path": path})
    for p in problems:
        print(f"[{p['status'].upper():<7}] {p['tool']} v{p['version']} — {p['path']}")
    print(f"Verified {checked} tool(s): {len(problems)} problem(s)")
    if not problems:
        print("OK: all registered tools match their recorded hashes")
    return 1 if problems else 0


def cmd_update(args):
    """Re-register a changed tool file as a new version (keeps history + backup)."""
    return cmd_register(args)


def main():
    parser = argparse.ArgumentParser(description="Persistent versioned registry of generated tools.")
    parser.add_argument("--registry", default=DEFAULT_REGISTRY, help="Path to registry.json")
    parser.add_argument("--backup-dir", default=DEFAULT_BACKUP_DIR, help="Directory for version backups")
    sub = parser.add_subparsers(dest="command", required=True)

    p_reg = sub.add_parser("register", help="Register a tool (version 1) ")
    p_reg.add_argument("tool", help="Path to the generated tool file")
    p_reg.add_argument("--spec", help="Tool spec JSON used to generate it")
    p_reg.set_defaults(func=cmd_register)

    p_upd = sub.add_parser("update", help="Register a new version of an existing tool")
    p_upd.add_argument("tool", help="Path to the updated tool file")
    p_upd.add_argument("--spec", help="Tool spec JSON")
    p_upd.set_defaults(func=cmd_update)

    p_list = sub.add_parser("list", help="List registered tools")
    p_list.set_defaults(func=cmd_list)

    p_show = sub.add_parser("show", help="Show full history of a tool")
    p_show.add_argument("name")
    p_show.set_defaults(func=cmd_show)

    p_rb = sub.add_parser("rollback", help="Restore a previous version of a tool")
    p_rb.add_argument("name")
    p_rb.add_argument("--version", type=int, help="Target version (default: previous)")
    p_rb.set_defaults(func=cmd_rollback)

    p_ver = sub.add_parser("verify", help="Check registered tools against their recorded hashes")
    p_ver.set_defaults(func=cmd_verify)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
