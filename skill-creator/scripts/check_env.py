#!/usr/bin/env python3
"""Inspect the host environment before generating or installing a skill."""

import argparse
import json
import os
import platform
import shutil
import sys

TOOLS = ["git", "node", "npm", "pip", "pip3", "uv", "docker", "jq", "zip", "unzip", "curl", "wget", "python3"]


def inspect():
    report = {
        "python_version": platform.python_version(),
        "python_executable": sys.executable,
        "platform": platform.platform(),
        "architecture": platform.machine(),
        "cwd": os.getcwd(),
        "cwd_writable": os.access(os.getcwd(), os.W_OK),
        "home": os.path.expanduser("~"),
        "tools": {tool: shutil.which(tool) for tool in TOOLS},
    }
    return report


def main():
    parser = argparse.ArgumentParser(description="Inspect host environment for skill support.")
    parser.add_argument("--json", action="store_true", help="Emit JSON instead of text.")
    args = parser.parse_args()

    report = inspect()
    if args.json:
        print(json.dumps(report, indent=2))
        return 0

    print("Host environment report")
    print("=" * 40)
    print(f"Python:      {report['python_version']} ({report['python_executable']})")
    print(f"Platform:    {report['platform']}")
    print(f"Arch:        {report['architecture']}")
    print(f"Working dir: {report['cwd']} (writable: {report['cwd_writable']})")
    print("Tools:")
    for tool, path in report["tools"].items():
        status = path if path else "NOT FOUND"
        print(f"  {tool:<10} {status}")
    missing = [t for t, p in report["tools"].items() if not p]
    if missing:
        print(f"\nNote: not available: {', '.join(missing)}")
        print("Do not generate scripts that require missing tools.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
