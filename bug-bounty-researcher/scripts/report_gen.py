#!/usr/bin/env python3
"""Generate draft vulnerability reports for HackerOne, Bugcrowd, and Immunefi.

Hard gate: a finding is only rendered into a submittable draft when it is
validated, carries a CVSS vector, and references hashed evidence. Unverified
findings are refused — reports are never auto-submitted, only drafted for
human review.
"""

import argparse
import json
import os
import sys

PLATFORMS = ("hackerone", "bugcrowd", "immunefi")

REQUIRED_FIELDS = (
    "title", "target", "vulnerability_class", "cvss_vector",
    "severity", "description", "impact", "steps_to_reproduce",
    "evidence_sha256", "validation_status", "researcher", "program",
)


def load_finding(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def render(template, finding):
    out = template
    for key, value in finding.items():
        out = out.replace("{{" + key.upper() + "}}", str(value))
    return out


def check_submittable(finding):
    missing = [f for f in REQUIRED_FIELDS if not str(finding.get(f, "")).strip()]
    if missing:
        return False, "missing required fields: " + ", ".join(missing)
    if str(finding.get("validation_status", "")).lower() != "validated":
        return False, "finding is not validated; attach reproducible evidence before drafting a report"
    if len(str(finding.get("evidence_sha256", ""))) < 16:
        return False, "finding has no hashed evidence attached"
    return True, "ok"


def main():
    parser = argparse.ArgumentParser(description="Generate a draft bug bounty report.")
    parser.add_argument("generate", help="Generate a report draft")
    parser.add_argument("--platform", required=True, choices=PLATFORMS)
    parser.add_argument("--finding", required=True, help="Validated finding JSON")
    parser.add_argument("--template-dir", required=True, help="Directory with <platform>-report.md templates")
    parser.add_argument("-o", "--output", help="Output file (default: stdout)")
    args = parser.parse_args()

    finding = load_finding(args.finding)
    ok, reason = check_submittable(finding)
    if not ok:
        print(f"REFUSED: {reason}", file=sys.stderr)
        return 4
    template_path = os.path.join(args.template_dir, f"{args.platform}-report.md")
    if not os.path.isfile(template_path):
        print(f"error: template not found: {template_path}", file=sys.stderr)
        return 2
    with open(template_path, encoding="utf-8") as fh:
        template = fh.read()
    report = render(template, finding)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(report)
        print(f"draft written to {args.output}")
    else:
        print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
