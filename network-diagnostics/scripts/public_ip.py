#!/usr/bin/env python3
"""Detect the public IP address via multiple independent HTTPS endpoints.

Prints a JSON object with every endpoint that answered and a consensus IP.
Standard library only. Read-only: makes outbound GET requests to public
IP-echo services.
"""

import json
import sys
import urllib.request

ENDPOINTS = [
    "https://api64.ipify.org",
    "https://api.ipify.org",
    "https://icanhazip.com",
    "https://ifconfig.me/ip",
]


def fetch(url, timeout=8):
    req = urllib.request.Request(url, headers={"User-Agent": "network-diagnostics/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "replace").strip()


def main():
    results = {}
    for url in ENDPOINTS:
        try:
            results[url] = fetch(url)
        except Exception as exc:
            results[url] = f"error: {exc}"
    answers = [v for v in results.values() if v and not v.startswith("error:")]
    consensus = max(set(answers), key=answers.count) if answers else None
    print(json.dumps({"endpoints": results, "consensus": consensus,
                      "agreement": len(set(answers)) <= 1}, indent=2))
    return 0 if consensus else 1


if __name__ == "__main__":
    sys.exit(main())
