#!/usr/bin/env python3
"""Environment and tool capability detection, including installed skills.

Stdlib only. Never makes network calls. Reports only whether credential-like
environment variables are SET (names only, never values).
"""

import argparse
import json
import os
import platform
import re
import shutil
import sys

TOOLS = ["git", "node", "npm", "pip", "pip3", "uv", "docker", "jq", "zip", "unzip", "python3"]

CREDENTIAL_ENV_VARS = [
    "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GOOGLE_API_KEY", "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY", "GITHUB_TOKEN", "SLACK_TOKEN",
]

SKILL_NAME_RE = re.compile(r"^name:\s*([^\s]+)", re.M)


def detect_environment(skills_root=None):
    """Return a report of platform, tools, writable cwd, and env var presence."""
    cwd = os.getcwd()
    report = {
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "architecture": platform.machine(),
        "cwd": cwd,
        "cwd_writable": os.access(cwd, os.W_OK),
        "tools": {tool: shutil.which(tool) for tool in TOOLS},
        "credential_env_vars_set": sorted(
            name for name in CREDENTIAL_ENV_VARS if os.environ.get(name)
        ),
        "disk_free_bytes": shutil.disk_usage(cwd).free,
    }
    if skills_root:
        report["skills"] = detect_skills(skills_root)
    return report


def detect_skills(skills_root):
    """Scan a skills root for installed skills and flag name conflicts.

    A skill is any subdirectory containing a SKILL.md. Returns a list of
    {dir, name, has_frontmatter} plus a conflicts list against 'self-healing'.
    """
    skills_root = os.path.abspath(skills_root)
    skills = []
    conflicts = []
    if not os.path.isdir(skills_root):
        return {"root": skills_root, "installed": [], "conflicts": [], "error": "skills root not found"}
    for name in sorted(os.listdir(skills_root)):
        skill_dir = os.path.join(skills_root, name)
        skill_md = os.path.join(skill_dir, "SKILL.md")
        if not (os.path.isdir(skill_dir) and os.path.isfile(skill_md)):
            continue
        with open(skill_md, encoding="utf-8", errors="replace") as fh:
            head = fh.read(4096)
        match = SKILL_NAME_RE.search(head)
        declared = match.group(1).strip() if match else None
        entry = {"dir": name, "declared_name": declared, "frontmatter_ok": head.startswith("---")}
        skills.append(entry)
        if declared == "self-healing" or name == "self-healing":
            if name != "self-healing" or declared != "self-healing":
                conflicts.append(entry)
    return {"root": skills_root, "installed": skills, "conflicts": conflicts}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Detect host environment, tools, and installed skills.")
    parser.add_argument("--skills-root", default=None, help="Directory containing installed skills")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    report = detect_environment(args.skills_root)
    if args.json or not sys.stdout.isatty():
        print(json.dumps(report, indent=2))
    else:
        print(f"Python {report['python_version']} on {report['platform']} ({report['architecture']})")
        print(f"cwd: {report['cwd']} (writable: {report['cwd_writable']})")
        missing = [t for t, p in report["tools"].items() if not p]
        print("tools: " + (", ".join(sorted(report["tools"])) if not missing else
                            "available: " + ", ".join(t for t, p in report["tools"].items() if p)))
        if missing:
            print("missing: " + ", ".join(missing))
        print("credential env vars set (names only): " + (", ".join(report["credential_env_vars_set"]) or "none"))
        if "skills" in report:
            sk = report["skills"]
            print(f"installed skills: {len(sk.get('installed', []))}")
            for s in sk.get("installed", []):
                print(f"  - {s['dir']} (declared: {s['declared_name']})")
            if sk.get("conflicts"):
                print("CONFLICTS with self-healing: " + json.dumps(sk["conflicts"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
