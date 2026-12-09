#!/usr/bin/env python3
"""Detect host environment capabilities and supported runtimes for generated tools."""

import argparse
import json
import platform
import shutil
import sys

RUNTIMES = {
    "python": lambda: platform.python_version(),
    "bash": lambda: _version(["bash", "--version"]),
    "node": lambda: _version(["node", "--version"]),
    "npm": lambda: _version(["npm", "--version"]),
    "pip": lambda: _version([sys.executable, "-m", "pip", "--version"]),
    "jq": lambda: _version(["jq", "--version"]),
    "zip": lambda: shutil.which("zip") is not None,
    "git": lambda: _version(["git", "--version"]),
    "docker": lambda: shutil.which("docker") is not None,
}

SUPPORTED_LANGUAGES = ("python", "bash", "javascript", "cli")


def _version(cmd):
    import subprocess
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        return (out.stdout or out.stderr).strip().splitlines()[0] if (out.stdout or out.stderr) else None
    except (OSError, subprocess.SubprocessError):
        return None


def inspect():
    report = {
        "python_version": platform.python_version(),
        "python_executable": sys.executable,
        "platform": platform.platform(),
        "architecture": platform.machine(),
        "runtimes": {},
        "supported_tool_languages": [],
        "missing_for_language": {},
    }
    for name, probe in RUNTIMES.items():
        report["runtimes"][name] = probe()
    lang_requirements = {
        "python": ["python"],
        "bash": ["bash"],
        "javascript": ["node"],
        "cli": ["python"],
    }
    for lang in SUPPORTED_LANGUAGES:
        missing = [r for r in lang_requirements[lang] if not report["runtimes"].get(r)]
        report["missing_for_language"][lang] = missing
        if not missing:
            report["supported_tool_languages"].append(lang)
    return report


def main():
    parser = argparse.ArgumentParser(description="Detect host runtimes for tool generation.")
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    args = parser.parse_args()

    report = inspect()
    if args.json:
        print(json.dumps(report, indent=2))
        return 0

    print("Host runtime report")
    print("=" * 40)
    print(f"Python:   {report['python_version']} ({report['python_executable']})")
    print(f"Platform: {report['platform']} ({report['architecture']})")
    print("Runtimes:")
    for name, ver in report["runtimes"].items():
        print(f"  {name:<8} {ver if ver else 'NOT FOUND'}")
    print("Supported tool languages: " + (", ".join(report["supported_tool_languages"]) or "none"))
    for lang, missing in report["missing_for_language"].items():
        if missing:
            print(f"  {lang}: unavailable (missing {', '.join(missing)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
