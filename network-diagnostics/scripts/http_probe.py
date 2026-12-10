#!/usr/bin/env python3
"""Perform a single HTTP probe and classify the response.

Captures status code, reason, and the headers needed to interpret blocks and
rate limits (Retry-After, X-RateLimit-*, Server, Location, Content-Type).
Defaults to one GET request with no retries. Standard library only.
"""

import json
import sys
import urllib.error
import urllib.request

INTERESTING_HEADERS = [
    "server", "date", "content-type", "location", "retry-after",
    "x-ratelimit-limit", "x-ratelimit-remaining", "x-ratelimit-reset",
    "x-ratelimit-retry-after", "cf-ray", "cf-cache-status", "via", "age",
]


def classify(status):
    if status < 300:
        return "success"
    if status in (301, 302, 303, 307, 308):
        return "redirect"
    if status == 401:
        return "authentication-required"
    if status == 403:
        return "forbidden-possible-block"
    if status == 404:
        return "not-found"
    if status == 429:
        return "rate-limited"
    if status >= 500:
        return "server-error"
    return "other"


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    if not args:
        print("usage: http_probe.py [--head] <url>", file=sys.stderr)
        return 2
    url = args[0]
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    method = "HEAD" if "--head" in flags else "GET"
    req = urllib.request.Request(url, method=method,
                                 headers={"User-Agent": "network-diagnostics/1.0 (diagnostic probe)"})
    result = {"url": url, "method": method}
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            result["status"] = resp.status
            result["reason"] = resp.reason
            result["headers"] = {k.lower(): v for k, v in resp.headers.items()
                                 if k.lower() in INTERESTING_HEADERS}
    except urllib.error.HTTPError as exc:
        result["status"] = exc.code
        result["reason"] = exc.reason
        result["headers"] = {k.lower(): v for k, v in exc.headers.items()
                             if k.lower() in INTERESTING_HEADERS}
    except Exception as exc:
        result["status"] = None
        result["error"] = str(exc)
    if result.get("status") is not None:
        result["classification"] = classify(result["status"])
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
