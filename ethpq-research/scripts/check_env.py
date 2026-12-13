#!/usr/bin/env python3
"""Read-only environment and eligibility audit for an ETHPQ research run.

Checks tool availability, versions, gh authentication and account age against
the pq-ratchets 30-day minimum, and workspace writability. Prints a JSON
report. Never prints tokens or private keys.
"""

import json
import os
import re
import shutil
import subprocess
import sys

REQUIRED_TOOLS = ["git", "gh", "node", "python3", "curl", "jq"]
MIN_ACCOUNT_AGE_DAYS = 30


def run(cmd):
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        return out.returncode, out.stdout.strip(), out.stderr.strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, "", str(exc)


def main():
    report = {"tools": {}, "gh": {}, "workspace": {}, "eligible_hint": None}

    for tool in REQUIRED_TOOLS + ["lake", "lean", "elan", "solc", "anvil"]:
        report["tools"][tool] = shutil.which(tool)

    for name, cmd in [
        ("git", ["git", "--version"]),
        ("node", ["node", "--version"]),
        ("python3", ["python3", "--version"]),
    ]:
        code, out, _ = run(cmd)
        report["tools"][name + "_version"] = out if code == 0 else None

    code, out, _ = run(["gh", "auth", "status"])
    report["gh"]["authenticated"] = code == 0
    code, out, _ = run(["gh", "api", "user", "--jq", "{login, created_at}"])
    if code == 0:
        try:
            user = json.loads(out)
            report["gh"]["login"] = user.get("login")
            created = user.get("created_at", "")
            m = re.match(r"(\d{4})-(\d{2})-(\d{2})", created)
            if m:
                from datetime import date

                created_date = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                age_days = (date.today() - created_date).days
                report["gh"]["account_age_days"] = age_days
                report["gh"]["meets_30_day_minimum"] = age_days >= MIN_ACCOUNT_AGE_DAYS
        except (ValueError, KeyError):
            report["gh"]["parse_error"] = True
    else:
        report["gh"]["user_query_failed"] = True

    cwd = os.getcwd()
    report["workspace"]["cwd"] = cwd
    report["workspace"]["writable"] = os.access(cwd, os.W_OK)

    meets = report["gh"].get("meets_30_day_minimum")
    report["eligible_hint"] = (
        "account age OK" if meets else "account too young or unknown for pq-ratchets"
    )

    json.dump(report, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
