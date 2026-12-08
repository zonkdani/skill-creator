#!/usr/bin/env python3
"""Diagnose CAPTCHA verification errors and recommend next steps.

Given an error code (or a state file containing one), print likely causes and
the recommended action. When the correct action is to stop because the website
restricts automated access, the report says so explicitly.
"""

import argparse
import json
import os
import sys

DIAGNOSES = {
    "timeout": {
        "likely_causes": [
            "The human did not complete the challenge within the page's time limit.",
            "The challenge expired because the browser session was idle.",
        ],
        "next_steps": [
            "Reload the page in the same authorized browser session.",
            "Ask the human to complete the fresh challenge.",
            "Re-run detect_captcha.py on a new snapshot to confirm it is cleared.",
        ],
        "respect_site_restrictions": False,
    },
    "challenge-loop": {
        "likely_causes": [
            "The site keeps re-presenting the challenge after it is solved.",
            "The browser session is missing cookies or is flagged as automated.",
        ],
        "next_steps": [
            "Verify in the real authorized browser (not a fresh incognito profile).",
            "Do not loop retries; after two failed attempts mark site-blocked and stop.",
        ],
        "respect_site_restrictions": True,
    },
    "site-blocked": {
        "likely_causes": [
            "The website returned 403/429 or an explicit block page.",
            "robots.txt or Terms of Service prohibit automated access.",
        ],
        "next_steps": [
            "Stop the task; do not evade the block or rotate identity.",
            "Report the restriction to the user with the URL and block evidence.",
        ],
        "respect_site_restrictions": True,
    },
    "session-expired": {
        "likely_causes": [
            "The authorized browser session was closed or its login expired.",
            "The state file points at a stale session reference.",
        ],
        "next_steps": [
            "Re-authenticate the human in the authorized browser.",
            "Update the session reference with captcha_state.py and retry once.",
        ],
        "respect_site_restrictions": False,
    },
    "invalid-sitekey": {
        "likely_causes": [
            "Detection matched a marker but the widget is misconfigured on the site.",
            "The page embeds a provider script without an active challenge.",
        ],
        "next_steps": [
            "Confirm with the human whether a challenge is actually visible.",
            "If no visible challenge, treat detection as medium confidence and continue.",
        ],
        "respect_site_restrictions": False,
    },
    "not-detected": {
        "likely_causes": [
            "The snapshot does not contain known provider markers.",
            "The challenge is rendered by a custom or unlabeled widget.",
        ],
        "next_steps": [
            "Check visible text hints such as 'verify you are human'.",
            "Save a fresh snapshot and re-run detect_captcha.py.",
        ],
        "respect_site_restrictions": False,
    },
}

DEFAULT_CODE = "not-detected"


def diagnose(code, message=""):
    entry = DIAGNOSES.get(code)
    if entry is None:
        entry = {
            "likely_causes": ["Unknown error code; inspect the page and state file manually."],
            "next_steps": [
                "Re-run detect_captcha.py on a fresh snapshot.",
                "Check captcha_state.py status for recorded progress.",
                "If the site restricts automated access, stop and report it.",
            ],
            "respect_site_restrictions": True,
        }
    return {
        "code": code,
        "message": message,
        "likely_causes": entry["likely_causes"],
        "next_steps": entry["next_steps"],
        "stop_and_report_to_user": entry["respect_site_restrictions"],
    }


def main():
    parser = argparse.ArgumentParser(description="Diagnose a CAPTCHA verification error.")
    parser.add_argument("--code", help="Error code (timeout, challenge-loop, site-blocked, session-expired, invalid-sitekey, not-detected)")
    parser.add_argument("--message", default="", help="Human-readable description of what happened")
    parser.add_argument("--state", help="Read the last error code from a captcha_state.py state file")
    args = parser.parse_args()

    code = args.code
    message = args.message
    if code is None and args.state:
        if os.path.isfile(args.state):
            with open(args.state, encoding="utf-8") as fh:
                state = json.load(fh)
            err = state.get("error") or {}
            code = err.get("code")
            message = message or err.get("message", "")
        else:
            print(json.dumps({"error": f"state file not found: {args.state}"}), file=sys.stderr)
            return 2
    code = code or DEFAULT_CODE

    print(json.dumps(diagnose(code, message), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
