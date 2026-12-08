#!/usr/bin/env python3
"""Detect CAPTCHA / human-verification challenges in a saved HTML snapshot.

Reads a local HTML file (or stdin with '-') and reports which providers are
present: reCAPTCHA, hCaptcha, Cloudflare Turnstile, or a Cloudflare challenge
interstitial. Prints a JSON report. Exit code 1 when a challenge is detected,
0 when the page looks clean, 2 on usage/IO errors.
"""

import argparse
import json
import re
import sys

PROVIDERS = {
    "recaptcha": {
        "label": "reCAPTCHA",
        "patterns": [
            r"g-recaptcha(?:-response)?",
            r"grecaptcha\s*\.",
            r"google\.com/recaptcha/api(?:\.js|/enterprise)",
            r"recaptcha/anchor",
            r"recaptcha/api\.js",
            r"data-sitekey",
        ],
        "required_marker": "recaptcha",
    },
    "hcaptcha": {
        "label": "hCaptcha",
        "patterns": [
            r"h-captcha(?:-response)?",
            r"hcaptcha\.com",
            r"data-sitekey",
        ],
        "required_marker": "hcaptcha",
    },
    "turnstile": {
        "label": "Cloudflare Turnstile",
        "patterns": [
            r"cf-turnstile(?:-response)?",
            r"challenges\.cloudflare\.com/turnstile",
            r"challenges\.cloudflare\.com",
            r"data-sitekey",
        ],
        "required_marker": "turnstile|cloudflare",
    },
    "cloudflare-challenge": {
        "label": "Cloudflare challenge interstitial",
        "patterns": [
            r"cf-chl[a-z-]*",
            r"__cf_chl_[a-z_]+",
            r"challenges\.cloudflare\.com",
            r"cf-browser-verification",
            r"Cloudflare Ray ID",
            r"Attention Required",
            r"cf-wrapper",
        ],
        "required_marker": "cf-|cloudflare",
    },
}

TEXT_HINTS = [
    r"verify you are human",
    r"verify that you are not a robot",
    r"complete the security check",
    r"unusual traffic",
    r"are you a robot",
]


def detect(html):
    lowered = html.lower()
    results = []
    for key, spec in PROVIDERS.items():
        found = []
        for pat in spec["patterns"]:
            for match in re.finditer(pat, lowered):
                found.append(match.group(0))
        required = re.search(spec["required_marker"], lowered)
        if required:
            unique = sorted(set(found))
            confidence = "high" if len(unique) >= 2 else "medium"
            results.append({
                "provider": key,
                "label": spec["label"],
                "confidence": confidence,
                "markers": unique,
            })
    text_hits = sorted({m.group(0) for pat in TEXT_HINTS for m in re.finditer(pat, lowered)})
    detected = bool(results) or bool(text_hits)
    if results:
        action = "pause-task-and-request-human-verification"
    elif text_hits:
        action = "inspect-page-manually-possible-unlabeled-challenge"
    else:
        action = "continue-task"
    return {
        "detected": detected,
        "challenges": results,
        "text_hints": text_hits,
        "human_verification_required": detected,
        "recommended_action": action,
        "note": "Never solve or bypass automatically; a human must verify in the authorized browser.",
    }


def main():
    parser = argparse.ArgumentParser(description="Detect CAPTCHA challenges in a saved HTML page.")
    parser.add_argument("snapshot", help="Path to a saved HTML file, or '-' to read stdin")
    parser.add_argument("--json", action="store_true", help="Emit JSON (always emitted; flag kept for clarity)")
    args = parser.parse_args()

    try:
        if args.snapshot == "-":
            html = sys.stdin.read()
        else:
            with open(args.snapshot, encoding="utf-8", errors="replace") as fh:
                html = fh.read()
    except OSError as exc:
        print(json.dumps({"error": f"cannot read snapshot: {exc}"}), file=sys.stderr)
        return 2

    report = detect(html)
    print(json.dumps(report, indent=2))
    return 1 if report["detected"] else 0


if __name__ == "__main__":
    sys.exit(main())
