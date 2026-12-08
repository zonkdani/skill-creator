#!/usr/bin/env python3
"""CVSS v3.1 base score calculator (public FIRST specification, stdlib only)."""

import argparse
import json
import re
import sys

AV = {"N": 0.85, "A": 0.62, "L": 0.55, "P": 0.2}
AC = {"L": 0.77, "H": 0.44}
UI = {"N": 0.85, "R": 0.62}
CIA = {"H": 0.56, "L": 0.22, "N": 0.0}
PR_U = {"N": 0.85, "L": 0.62, "H": 0.27}
PR_C = {"N": 0.85, "L": 0.68, "H": 0.50}

VECTOR_RE = re.compile(
    r"^CVSS:3\.1/"
    r"AV:([NALP])/AC:([LH])/PR:([NLH])/UI:([NR])/S:([UC])/"
    r"C:([HLN])/I:([HLN])/A:([HLN])$"
)


def roundup(value):
    int_input = round(value * 100000)
    if int_input % 10000 == 0:
        return int_input / 100000.0
    return (int_input // 10000 + 1) / 10.0


def base_score(vector):
    m = VECTOR_RE.match(vector.strip())
    if not m:
        raise ValueError(f"invalid CVSS:3.1 vector: {vector!r}")
    av, ac, pr, ui, s, c, i, a = m.groups()
    iss = 1 - (1 - CIA[c]) * (1 - CIA[i]) * (1 - CIA[a])
    if s == "U":
        impact = 6.42 * iss
    else:
        impact = 7.52 * (iss - 0.029) - 3.25 * (iss - 0.02) ** 15
    pr_weight = (PR_C if s == "C" else PR_U)[pr]
    exploitability = 8.22 * AV[av] * AC[ac] * pr_weight * UI[ui]
    if impact <= 0:
        return 0.0
    if s == "U":
        return roundup(min(impact + exploitability, 10))
    return roundup(min(1.08 * (impact + exploitability), 10))


def severity(score):
    if score == 0:
        return "None"
    if score < 4.0:
        return "Low"
    if score < 7.0:
        return "Medium"
    if score < 9.0:
        return "High"
    return "Critical"


def main():
    parser = argparse.ArgumentParser(description="Compute a CVSS v3.1 base score.")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("score", help="Score a vector")
    p.add_argument("--vector", required=True, help="e.g. CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H")
    p.add_argument("--json", action="store_true")
    p2 = sub.add_parser("rate", help="Rate a numeric score")
    p2.add_argument("--score", required=True, type=float)
    args = parser.parse_args()

    if args.command == "score":
        try:
            score = base_score(args.vector)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        if args.json:
            print(json.dumps({"vector": args.vector, "base_score": score, "severity": severity(score)}))
        else:
            print(f"{score:.1f} ({severity(score)})")
        return 0
    print(severity(args.score))
    return 0


if __name__ == "__main__":
    sys.exit(main())
