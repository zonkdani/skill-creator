#!/usr/bin/env python3
"""Evidence collection, integrity hashing, and reproducibility checks.

`collect` stores a transcript plus metadata and records its SHA-256 in a
manifest. `verify` recomputes the hash to detect tampering or corruption.
`reproduce` re-issues the recorded request (safe GET/HEAD methods only) against
a scope-checked target and compares the response digest, proving the finding
is reproducible. Active re-testing requires the same authorization gate as
any active testing.
"""

import argparse
import hashlib
import json
import os
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scope_guard

SAFE_METHODS = {"GET", "HEAD"}


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def manifest_path(evidence_dir):
    return os.path.join(evidence_dir, "manifest.json")


def load_manifest(evidence_dir):
    path = manifest_path(evidence_dir)
    if not os.path.exists(path):
        return {"entries": {}}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def save_manifest(evidence_dir, manifest):
    with open(manifest_path(evidence_dir), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)


def collect(evidence_dir, name, transcript, meta):
    os.makedirs(evidence_dir, exist_ok=True)
    dest = os.path.join(evidence_dir, f"{name}.txt")
    with open(transcript, "rb") as src, open(dest, "wb") as out:
        out.write(src.read())
    digest = sha256_file(dest)
    manifest = load_manifest(evidence_dir)
    with open(meta, encoding="utf-8") as fh:
        meta_obj = json.load(fh)
    manifest.setdefault("entries", {})[name] = {
        "file": os.path.basename(dest),
        "sha256": digest,
        "meta": meta_obj,
    }
    save_manifest(evidence_dir, manifest)
    return digest


def verify(evidence_dir, name):
    manifest = load_manifest(evidence_dir)
    entry = manifest.get("entries", {}).get(name)
    if not entry:
        return False, f"no manifest entry named {name!r}"
    path = os.path.join(evidence_dir, entry["file"])
    if not os.path.exists(path):
        return False, f"evidence file missing: {entry['file']}"
    digest = sha256_file(path)
    if digest != entry["sha256"]:
        return False, f"hash mismatch: expected {entry['sha256']}, got {digest}"
    return True, digest


def reproduce(evidence_dir, name, scope_path, confirm):
    manifest = load_manifest(evidence_dir)
    entry = manifest.get("entries", {}).get(name)
    if not entry:
        return False, f"no manifest entry named {name!r}"
    req = entry.get("meta", {}).get("request")
    if not req:
        return False, "manifest entry has no recorded request to reproduce"
    method = str(req.get("method", "GET")).upper()
    if method not in SAFE_METHODS:
        return False, f"refusing to re-issue non-safe method {method}; only GET/HEAD reproduction is allowed"
    url = req.get("url", "")
    scope = scope_guard.load_scope(scope_path)
    allowed, reason = scope_guard.decide(scope, url, active=True, confirm=confirm)
    if not allowed:
        return False, f"scope guard denied reproduction: {reason}"
    request = urllib.request.Request(url, method=method, headers=req.get("headers") or {})
    with urllib.request.urlopen(request, timeout=15) as resp:
        body = resp.read()
    digest = hashlib.sha256(body).hexdigest()
    expected = entry.get("meta", {}).get("response_sha256")
    if expected and digest != expected:
        return False, f"response digest changed: expected {expected}, got {digest}"
    return True, digest


def main():
    parser = argparse.ArgumentParser(description="Evidence collection and reproducibility checks.")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("collect")
    p.add_argument("--evidence-dir", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--transcript", required=True, help="HTTP transcript file to preserve")
    p.add_argument("--meta", required=True, help="JSON metadata (may include request/response_sha256)")
    p = sub.add_parser("verify")
    p.add_argument("--evidence-dir", required=True)
    p.add_argument("--name", required=True)
    p = sub.add_parser("reproduce")
    p.add_argument("--evidence-dir", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--scope", required=True)
    p.add_argument("--confirm-authorization", action="store_true")
    args = parser.parse_args()

    if args.command == "collect":
        digest = collect(args.evidence_dir, args.name, args.transcript, args.meta)
        print(f"collected {args.name} sha256={digest}")
        return 0
    if args.command == "verify":
        ok, detail = verify(args.evidence_dir, args.name)
        print(("OK: " if ok else "FAIL: ") + detail)
        return 0 if ok else 1
    ok, detail = reproduce(args.evidence_dir, args.name, args.scope, args.confirm_authorization)
    print(("REPRODUCED: " if ok else "NOT-REPRODUCED: ") + detail)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
