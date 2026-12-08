#!/usr/bin/env python3
"""Authorized reconnaissance and source auditing helpers.

- headers: passive GET (after scope check) to inventory security headers.
- scan-source: audit a local code checkout for dependency manifests,
  known-vulnerable versions, and risky patterns.
- probe-reflected: ACTIVE, gated probe for reflected input using a benign
  unique marker. Requires check-active authorization and --confirm-authorization.
"""

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scope_guard

SECURITY_HEADERS = [
    "content-security-policy", "x-frame-options", "x-content-type-options",
    "strict-transport-security", "referrer-policy", "permissions-policy",
]

MANIFESTS = {
    "requirements.txt": "pip", "package.json": "npm", "pom.xml": "maven",
    "build.gradle": "gradle", "Gemfile": "bundler", "go.mod": "gomod",
    "Cargo.toml": "cargo", "composer.json": "composer", "Pipfile": "pipenv",
}

# Curated examples of known-vulnerable version ranges. Always verify against
# current vendor advisories and public databases before reporting.
KNOWN_ISSUES = [
    {"manifest": "pom.xml", "artifact_hint": "log4j-core", "max_version": "2.17.1",
     "ref": "CVE-2021-44228 (log4shell) - upgrade log4j-core"},
    {"manifest": "package.json", "artifact_hint": "lodash", "max_version": "4.17.21",
     "ref": "prototype pollution fixes - upgrade lodash"},
    {"manifest": "requirements.txt", "artifact_hint": "requests", "max_version": "2.32.0",
     "ref": "CVE-2024-35195 proxy credential leak - upgrade requests"},
]

RISKY_PATTERNS = [
    ("hardcoded-credential", re.compile(r"(?i)(api[_-]?key|passwd|secret)\s*[:=]\s*[\"'][^\"'\s]{8,}[\"']")),  # audit-ignore
    ("sql-concatenation", re.compile(r"(?i)(select|insert|update|delete)\s+.+\bwhere\b.+(\+|%)\s*\w")),
    ("unsafe-deserialization", re.compile(r"(?i)\b(pickle\.loads|yaml\.load\s*\(|marshal\.loads)\b")),
    ("shell-exec", re.compile(r"(?i)\b(os\.system|subprocess\.(call|run|Popen)\s*\([^)]*shell\s*=\s*True)\b")),
]

TEXT_EXT = {".py", ".js", ".ts", ".java", ".go", ".rb", ".php", ".cs", ".sol", ".rs", ".sh", ".yaml", ".yml", ".json", ".txt", ""}


def http_get(url, timeout=15):
    req = urllib.request.Request(url, method="GET", headers={"User-Agent": "bug-bounty-passive-recon/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, dict(resp.headers), resp.read().decode("utf-8", "replace")


def cmd_headers(args):
    scope = scope_guard.load_scope(args.scope)
    allowed, reason = scope_guard.decide(scope, args.target, active=False)
    if not allowed:
        print(f"DENIED: {reason}", file=sys.stderr)
        return 1
    try:
        status, headers, body = http_get(args.target)
    except (urllib.error.URLError, OSError) as exc:
        print(f"error: request failed: {exc}", file=sys.stderr)
        return 2
    lower = {k.lower(): v for k, v in headers.items()}
    report = {
        "target": args.target,
        "status": status,
        "server": lower.get("server", ""),
        "security_headers": {h: lower.get(h, "") for h in SECURITY_HEADERS},
        "missing_security_headers": [h for h in SECURITY_HEADERS if h not in lower],
        "body_length": len(body),
    }
    print(json.dumps(report, indent=2))
    return 0


def version_tuple(v):
    parts = re.findall(r"\d+", v)
    return tuple(int(p) for p in parts[:4]) if parts else (0,)


def scan_manifest(path, manifest_type):
    findings = []
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            content = fh.read()
    except OSError:
        return findings
    for issue in KNOWN_ISSUES:
        if issue["manifest"] != os.path.basename(path):
            continue
        if issue["artifact_hint"].split("-")[0] not in content.lower():
            continue
        for line in content.splitlines():
            if issue["artifact_hint"].split("-")[0] in line.lower():
                m = re.search(r"(\d+\.\d+(?:\.\d+)?)", line)
                if m and version_tuple(m.group(1)) < version_tuple(issue["max_version"]):
                    findings.append({"file": path, "issue": issue["ref"], "line": line.strip()[:120]})
    return findings


def scan_source_file(path):
    findings = []
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for lineno, line in enumerate(fh, 1):
                if "audit-ignore" in line:
                    continue
                for label, regex in RISKY_PATTERNS:
                    if regex.search(line):
                        findings.append({"file": path, "line": lineno, "pattern": label, "content": line.strip()[:120]})
    except OSError:
        pass
    return findings


def cmd_scan_source(args):
    root = os.path.abspath(args.path)
    if not os.path.isdir(root):
        print(f"error: {root} is not a directory", file=sys.stderr)
        return 2
    manifest_findings = []
    source_findings = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in ("__pycache__", ".git", "node_modules", ".venv")]
        for fname in filenames:
            full = os.path.join(dirpath, fname)
            if fname in MANIFESTS:
                manifest_findings.extend(scan_manifest(full, MANIFESTS[fname]))
            ext = os.path.splitext(fname)[1].lower()
            if ext in TEXT_EXT:
                source_findings.extend(scan_source_file(full))
    report = {
        "root": root,
        "dependency_findings": manifest_findings,
        "source_findings": source_findings,
        "summary": {"dependency": len(manifest_findings), "source": len(source_findings)},
    }
    print(json.dumps(report, indent=2))
    return 0


def cmd_probe_reflected(args):
    scope = scope_guard.load_scope(args.scope)
    allowed, reason = scope_guard.decide(scope, args.target, active=True, confirm=args.confirm_authorization)
    if not allowed:
        print(f"DENIED: {reason}", file=sys.stderr)
        return 1
    marker = args.marker or "bbprobe7f3a9c"
    sep = "&" if "?" in args.target else "?"
    url = f"{args.target}{sep}{args.param}={marker}"
    try:
        status, headers, body = http_get(url)
    except (urllib.error.URLError, OSError) as exc:
        print(f"error: request failed: {exc}", file=sys.stderr)
        return 2
    reflected = marker in body
    report = {
        "target": url,
        "status": status,
        "marker": marker,
        "reflected": reflected,
        "assessment": "candidate reflected input (review for XSS context)" if reflected else "not reflected",
    }
    print(json.dumps(report, indent=2))
    return 0


def main():
    parser = argparse.ArgumentParser(description="Authorized recon and source auditing.")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("headers", help="Passive security-header inventory (GET only)")
    p.add_argument("--target", required=True)
    p.add_argument("--scope", required=True)
    p = sub.add_parser("scan-source", help="Audit a local code checkout for dependency/source issues")
    p.add_argument("--path", required=True)
    p = sub.add_parser("probe-reflected", help="ACTIVE benign reflected-input probe (requires active authorization)")
    p.add_argument("--target", required=True)
    p.add_argument("--param", default="q")
    p.add_argument("--marker", default="")
    p.add_argument("--scope", required=True)
    p.add_argument("--confirm-authorization", action="store_true")
    args = parser.parse_args()

    if args.command == "headers":
        return cmd_headers(args)
    if args.command == "scan-source":
        return cmd_scan_source(args)
    return cmd_probe_reflected(args)


if __name__ == "__main__":
    sys.exit(main())
