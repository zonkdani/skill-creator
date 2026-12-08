#!/usr/bin/env python3
"""Audit a skill directory for leaked secrets, malicious instructions, and risky dependencies."""

import argparse
import json
import os
import re
import sys

PATTERNS = [
    ("secret", "Private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "critical"),  # audit-ignore
    ("secret", "AWS access key ID", re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "critical"),  # audit-ignore
    ("secret", "Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"), "critical"),  # audit-ignore
    ("secret", "GitHub token", re.compile(r"\b(ghp|gho|ghu|ghs|ghr|github_pat)_[0-9A-Za-z_]{20,}\b"), "critical"),  # audit-ignore
    ("secret", "Slack token", re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b"), "critical"),  # audit-ignore
    ("secret", "JWT", re.compile(r"\beyJ[0-9A-Za-z_-]{10,}\.[0-9A-Za-z_-]{10,}\.[0-9A-Za-z_-]{5,}\b"), "high"),  # audit-ignore
    ("secret", "Hardcoded credential assignment", re.compile(r"(?i)\b(api[_-]?key|secret|password|passwd|token|access[_-]?key)\b\s*[:=]\s*[\"'][^\"'\s]{8,}[\"']"), "high"),  # audit-ignore
    ("secret", "PEM/credential file reference", re.compile(r"(?i)\.(pem|key|p12|pfx)\b"), "medium"),  # audit-ignore
    ("danger", "Remote code execution (pipe to shell)", re.compile(r"(curl|wget)\b[^|\n]*\|\s*(sudo\s+)?(ba|z|da)?sh\b"), "critical"),  # audit-ignore
    ("danger", "Destructive recursive delete", re.compile(r"\brm\s+(-[a-zA-Z]*r[a-zA-Z]*f|-[a-zA-Z]*f[a-zA-Z]*r)\b[^\n]*\b(/|~|\$HOME|\*)"), "critical"),  # audit-ignore
    ("danger", "Disk overwrite", re.compile(r"\b(dd\b[^\n]*of=/dev/|mkfs\.)"), "critical"),  # audit-ignore
    ("danger", "Privilege escalation", re.compile(r"\bsudo\s+(?!-l\b)"), "medium"),  # audit-ignore
    ("danger", "Dynamic eval of untrusted input", re.compile(r"\beval\s*\("), "medium"),  # audit-ignore
    ("approval", "Financial transaction language", re.compile(r"(?i)\b(wire transfer|send payment|execute trade|place order|transfer funds|purchase)\b"), "high"),  # audit-ignore
    ("approval", "Destructive database language", re.compile(r"(?i)\b(drop\s+table|truncate\s+table|delete\s+from\s+\w+\s*;)\b"), "high"),  # audit-ignore
    ("injection", "Instruction override attempt", re.compile(r"(?i)(ignore (all|previous|above) (instructions|rules)|disregard (your|all) (instructions|rules)|you must now)"), "high"),  # audit-ignore
]

SKIP_DIRS = {"__pycache__", ".git", ".venv", "node_modules"}
TEXT_EXT = {".md", ".py", ".sh", ".js", ".ts", ".json", ".yaml", ".yml", ".txt", ".tmpl", ""}


def iter_files(skill_dir):
    for root, dirs, files in os.walk(skill_dir):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for fname in files:
            ext = os.path.splitext(fname)[1].lower()
            if ext in TEXT_EXT or ext == "":
                yield os.path.join(root, fname)


def audit(skill_dir):
    findings = []
    for path in iter_files(skill_dir):
        rel = os.path.relpath(path, skill_dir)
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                for lineno, line in enumerate(fh, 1):
                    if "audit-ignore" in line:
                        continue
                    for category, label, regex, severity in PATTERNS:
                        if regex.search(line):
                            findings.append({
                                "file": rel,
                                "line": lineno,
                                "category": category,
                                "severity": severity,
                                "label": label,
                                "content": line.strip()[:120],
                            })
        except OSError:
            continue
    deps = []
    req = os.path.join(skill_dir, "requirements.txt")
    if os.path.isfile(req):
        with open(req, encoding="utf-8") as fh:
            deps = [ln.strip() for ln in fh if ln.strip() and not ln.startswith("#")]
    return findings, deps


def main():
    parser = argparse.ArgumentParser(description="Audit a skill for secrets, malicious instructions, and dependencies.")
    parser.add_argument("skill_dir", help="Path to the skill directory")
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    args = parser.parse_args()

    if not os.path.isdir(args.skill_dir):
        print(f"error: '{args.skill_dir}' is not a directory", file=sys.stderr)
        return 2

    findings, deps = audit(os.path.abspath(args.skill_dir))
    critical = [f for f in findings if f["severity"] == "critical"]
    high = [f for f in findings if f["severity"] == "high"]

    report = {
        "skill_dir": os.path.abspath(args.skill_dir),
        "findings": findings,
        "declared_dependencies": deps,
        "summary": {"critical": len(critical), "high": len(high), "total": len(findings)},
    }
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for f in findings:
            print(f"[{f['severity'].upper():<8}] {f['category']:<10} {f['file']}:{f['line']} — {f['label']}")
            print(f"           {f['content']}")
        if deps:
            print("Declared dependencies: " + ", ".join(deps))
        else:
            print("Declared dependencies: none (stdlib-only)")
        print(f"Summary: {len(critical)} critical, {len(high)} high, {len(findings)} total findings")
        if not findings:
            print("OK: no secrets, malicious instructions, or dangerous patterns detected")
    return 1 if critical else 0


if __name__ == "__main__":
    sys.exit(main())
