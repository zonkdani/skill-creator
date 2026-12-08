#!/usr/bin/env python3
"""Fingerprint findings, detect duplicates, and filter false positives.

A store is a JSON file: {"findings": [ ...finding objects with "fingerprint" ]}.
The fingerprint normalizes vulnerability class, target, endpoint, and
parameter so the same issue reported twice collapses to one entry.
"""

import argparse
import hashlib
import json
import os
import re
import sys

FP_STATUSES = {"false_positive", "not_reproducible", "out_of_scope", "informational_rejected"}


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def normalize(text):
    return re.sub(r"\s+", " ", str(text or "")).strip().lower()


def fingerprint(finding):
    """Stable fingerprint for a finding dict."""
    key = "|".join([
        normalize(finding.get("vulnerability_class")),
        normalize(finding.get("target")),
        normalize(finding.get("endpoint")),
        normalize(finding.get("parameter")),
    ])
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def load_store(path):
    if not os.path.exists(path):
        return {"findings": []}
    return load_json(path)


def save_store(path, store):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(store, fh, indent=2)
    os.replace(tmp, path)


def is_duplicate(store, finding):
    fp = fingerprint(finding)
    return any(f.get("fingerprint") == fp for f in store.get("findings", []))


def add_finding(store, finding):
    finding = dict(finding)
    finding["fingerprint"] = fingerprint(finding)
    if is_duplicate(store, finding):
        return store, False, finding["fingerprint"]
    store.setdefault("findings", []).append(finding)
    return store, True, finding["fingerprint"]


def is_false_positive(finding):
    if finding.get("false_positive") is True:
        return True
    if normalize(finding.get("validation_status")) in FP_STATUSES:
        return True
    return False


def active_findings(store):
    return [f for f in store.get("findings", []) if not is_false_positive(f)]


def main():
    parser = argparse.ArgumentParser(description="Duplicate detection and false-positive filtering.")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("fingerprint", help="Print the fingerprint of a finding JSON file")
    p.add_argument("--finding", required=True)
    p = sub.add_parser("add", help="Add a finding to the store unless it is a duplicate")
    p.add_argument("--store", required=True)
    p.add_argument("--finding", required=True)
    p = sub.add_parser("is-duplicate", help="Check whether a finding already exists in the store")
    p.add_argument("--store", required=True)
    p.add_argument("--finding", required=True)
    p = sub.add_parser("filter-fp", help="Print the store's findings with false positives removed (JSON)")
    p.add_argument("--store", required=True)
    args = parser.parse_args()

    if args.command == "fingerprint":
        print(fingerprint(load_json(args.finding)))
        return 0
    if args.command in ("add", "is-duplicate"):
        store = load_store(args.store)
        finding = load_json(args.finding)
        if args.command == "is-duplicate":
            print("duplicate" if is_duplicate(store, finding) else "new")
            return 0 if not is_duplicate(store, finding) else 3
        store, added, fp = add_finding(store, finding)
        save_store(args.store, store)
        print(f"{'added' if added else 'duplicate-rejected'} fingerprint={fp}")
        return 0 if added else 3
    store = load_store(args.store)
    print(json.dumps({"findings": active_findings(store)}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
