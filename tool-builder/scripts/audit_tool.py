#!/usr/bin/env python3
"""Security audit for generated tools: secrets, unsafe commands, unpinned deps, approval gates.

Also audits tool specs (--spec): dependency pins, reusable-function safety,
and workflow references.
"""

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
    ("secret", "Hardcoded credential assignment", re.compile(r"(?i)\b(api[_-]?key|secret|password|passwd|token|access[_-]?key)\b\s*[:=]\s*[\"'][^\"'\s]{8,}[\"']"), "critical"),  # audit-ignore
    ("danger", "Remote code execution (pipe to shell)", re.compile(r"(curl|wget)\b[^|\n]*\|\s*(sudo\s+)?(ba|z|da)?sh\b"), "critical"),  # audit-ignore
    ("danger", "Destructive recursive delete", re.compile(r"\brm\s+(-[a-zA-Z]*r[a-zA-Z]*f|-[a-zA-Z]*f[a-zA-Z]*r)\b[^\n]*\b(/|~|\$HOME|\*)"), "critical"),  # audit-ignore
    ("danger", "Disk overwrite", re.compile(r"\b(dd\b[^\n]*of=/dev/|mkfs\.)"), "critical"),  # audit-ignore
    ("danger", "Privilege escalation", re.compile(r"\bsudo\s+(?!-l\b)"), "medium"),  # audit-ignore
    ("danger", "Dynamic eval of untrusted input", re.compile(r"\beval\s*\("), "high"),  # audit-ignore
    ("danger", "Shell=True with formatted input", re.compile(r"shell\s*=\s*True"), "high"),
    ("danger", "Unsafe pickle load", re.compile(r"pickle\.loads?\s*\("), "high"),
    ("approval", "Financial transaction language", re.compile(r"(?i)\b(wire transfer|send payment|execute trade|place order|transfer funds|purchase)\b"), "high"),  # audit-ignore
    ("approval", "Destructive database language", re.compile(r"(?i)\b(drop\s+table|truncate\s+table|delete\s+from\s+\w+\s*;)\b"), "high"),  # audit-ignore
    ("injection", "Instruction override attempt", re.compile(r"(?i)(ignore (all|previous|above) (instructions|rules)|disregard (your|all) (instructions|rules)|you must now)"), "high"),  # audit-ignore
    ("exfil", "Env var dump to network", re.compile(r"(printenv|env\b)[^\n]{0,80}(curl|wget|nc\s|http)"), "high"),  # audit-ignore
]

TEXT_EXT = {".py", ".sh", ".js", ".ts", ".json", ".md", ".yaml", ".yml", ".txt", ".tmpl", ""}
SKIP_DIRS = {"__pycache__", ".git", ".venv", "node_modules", "registry-backups"}

PIN_RE = re.compile(r"^[A-Za-z0-9_.\-]+==[^\s]+$")
SPEC_PIN_RE = re.compile(r"^==[0-9][0-9A-Za-z.+\-_]*$")
FUNCTION_BANNED = ("import os", "import sys", "import subprocess", "import socket",
                   "eval(", "exec(", "open(", "__import__", "os.", "sys.", "subprocess.")  # audit-ignore


def iter_target_files(path):
    if os.path.isfile(path):
        return [path]
    out = []
    for root, dirs, files in os.walk(path):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for fname in files:
            if os.path.splitext(fname)[1].lower() in TEXT_EXT:
                out.append(os.path.join(root, fname))
    return out


def audit_path(path):
    findings = []
    deps = []
    files = iter_target_files(path)
    for fpath in files:
        rel = os.path.relpath(fpath, path) if os.path.isdir(path) else os.path.basename(fpath)
        if os.path.basename(fpath) in ("requirements.txt", "package.json"):
            with open(fpath, encoding="utf-8", errors="replace") as fh:
                for ln, line in enumerate(fh, 1):
                    line = line.strip()
                    if not line or line.startswith("#") or line.startswith("{") or line.startswith('"'):
                        continue
                    if not PIN_RE.match(line) and not line.startswith('"'):
                        deps.append({"file": rel, "line": ln, "entry": line, "pinned": False})
            continue
        with open(fpath, encoding="utf-8", errors="replace") as fh:
            for lineno, line in enumerate(fh, 1):
                if "audit-ignore" in line:
                    continue
                for category, label, regex, severity in PATTERNS:
                    if regex.search(line):
                        findings.append({"file": rel, "line": lineno, "category": category,
                                         "severity": severity, "label": label, "content": line.strip()[:120]})
    return findings, deps


def audit_spec(path):
    """Audit a tool spec: dependency pins, function safety, workflow references."""
    findings = []
    with open(path, encoding="utf-8") as fh:
        spec = json.load(fh)
    for dep in spec.get("dependencies", []):
        version = str(dep.get("version", ""))
        if not SPEC_PIN_RE.match(version):
            findings.append({"file": os.path.basename(path), "line": 0, "category": "dep",
                             "severity": "medium", "label": "Unpinned dependency in spec",
                             "content": "%s %s (must be an exact ==x.y.z pin)" % (dep.get("name"), version)})
    for name, code in spec.get("functions", {}).items():
        for token in FUNCTION_BANNED:
            if token in str(code):
                findings.append({"file": os.path.basename(path), "line": 0, "category": "danger",
                                 "severity": "high", "label": "Banned pattern in reusable function",
                                 "content": "function '%s' uses '%s'" % (name, token)})
    action_names = {a.get("name") for a in spec.get("actions", []) if isinstance(a, dict)}
    tool_names = {u.get("tool") for u in spec.get("uses", []) if isinstance(u, dict)}
    for flow in spec.get("workflows", []):
        for step in flow.get("steps", []):
            if step.get("action") and step["action"] not in action_names:
                findings.append({"file": os.path.basename(path), "line": 0, "category": "danger",
                                 "severity": "medium", "label": "Workflow step references unknown action",
                                 "content": "step '%s' -> action '%s'" % (step.get("name"), step["action"])})
            if step.get("tool") and step["tool"] not in tool_names:
                findings.append({"file": os.path.basename(path), "line": 0, "category": "danger",
                                 "severity": "medium", "label": "Workflow step references unlisted tool",
                                 "content": "step '%s' -> tool '%s' (not in 'uses')" % (step.get("name"), step["tool"])})
    return findings


def main():
    parser = argparse.ArgumentParser(description="Audit generated tool code for security issues.")
    parser.add_argument("path", help="Tool file or directory to audit")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--spec", action="store_true", help="Audit a tool spec JSON instead of code (deps, functions, workflows)")
    args = parser.parse_args()

    if not os.path.exists(args.path):
        print(f"error: '{args.path}' not found", file=sys.stderr)
        return 2

    if args.spec:
        try:
            findings = audit_spec(os.path.abspath(args.path))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"error: cannot read spec: {exc}", file=sys.stderr)
            return 2
        unpinned = [f for f in findings if f["category"] == "dep"]
        critical = [f for f in findings if f["severity"] == "critical"]
        high = [f for f in findings if f["severity"] == "high"]
        report = {"path": os.path.abspath(args.path), "findings": findings,
                  "unpinned_dependencies": unpinned,
                  "summary": {"critical": len(critical), "high": len(high), "total": len(findings),
                              "unpinned_deps": len(unpinned)}}
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            for f in findings:
                print(f"[{f['severity'].upper():<8}] {f['category']:<9} {f['file']}:{f['line']} — {f['label']}")
                print(f"            {f['content']}")
            print(f"Summary: {len(critical)} critical, {len(high)} high, {len(findings)} findings, {len(unpinned)} unpinned deps")
            if not findings:
                print("OK: no secrets, unsafe commands, or unpinned dependencies detected")
        return 1 if critical else 0

    findings, deps = audit_path(os.path.abspath(args.path))
    critical = [f for f in findings if f["severity"] == "critical"]
    high = [f for f in findings if f["severity"] == "high"]
    unpinned = [d for d in deps if not d["pinned"]]

    report = {"path": os.path.abspath(args.path), "findings": findings,
              "unpinned_dependencies": unpinned,
              "summary": {"critical": len(critical), "high": len(high), "total": len(findings),
                          "unpinned_deps": len(unpinned)}}
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for f in findings:
            print(f"[{f['severity'].upper():<8}] {f['category']:<9} {f['file']}:{f['line']} — {f['label']}")
            print(f"            {f['content']}")
        for d in unpinned:
            print(f"[MEDIUM  ] dep       {d['file']}:{d['line']} — unpinned dependency '{d['entry']}'")
        print(f"Summary: {len(critical)} critical, {len(high)} high, {len(findings)} findings, {len(unpinned)} unpinned deps")
        if not findings and not unpinned:
            print("OK: no secrets, unsafe commands, or unpinned dependencies detected")
    return 1 if critical else 0


if __name__ == "__main__":
    sys.exit(main())
