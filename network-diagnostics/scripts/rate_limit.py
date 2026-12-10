#!/usr/bin/env python3
"""Compute a compliant wait time and backoff schedule from rate-limit headers.

Accepts either explicit header values (--retry-after, --reset-epoch,
--remaining, --limit) or --probe <url> to fetch headers with a single request.
The output is always "wait at least this long"; this tool exists to help the
caller respect the limit, never to dodge it. Standard library only.
"""

import argparse
import json
import time
import urllib.error
import urllib.request


def wait_from_headers(headers, now):
    retry_after = headers.get("retry-after")
    if retry_after is not None:
        try:
            return max(0, int(float(retry_after)))
        except ValueError:
            pass
    reset = headers.get("x-ratelimit-reset")
    if reset is not None:
        try:
            return max(0, int(float(reset)) - int(now))
        except ValueError:
            pass
    return None


def probe(url):
    req = urllib.request.Request(url, method="GET",
                                 headers={"User-Agent": "network-diagnostics/1.0 (rate-limit check)"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, dict(resp.headers)
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers)


def main():
    p = argparse.ArgumentParser(description="Compliant rate-limit backoff calculator")
    p.add_argument("--probe", help="URL to probe once for rate-limit headers")
    p.add_argument("--retry-after", help="Retry-After header value in seconds")
    p.add_argument("--reset-epoch", help="X-RateLimit-Reset epoch seconds")
    p.add_argument("--remaining")
    p.add_argument("--limit")
    args = p.parse_args()

    now = time.time()
    headers = {}
    status = None
    if args.probe:
        status, headers = probe(args.probe)
        headers = {k.lower(): v for k, v in headers.items()}
    if args.retry_after:
        headers["retry-after"] = args.retry_after
    if args.reset_epoch:
        headers["x-ratelimit-reset"] = args.reset_epoch

    wait = wait_from_headers(headers, now)
    schedule = []
    if wait is not None:
        delay = wait
        for attempt in range(1, 4):
            schedule.append({"attempt": attempt, "wait_seconds": delay,
                             "earliest_utc": time.strftime(
                                 "%Y-%m-%dT%H:%M:%SZ", time.gmtime(now + delay))})
            delay = delay * 2 + 1

    out = {
        "status": status,
        "observed_headers": {k: v for k, v in headers.items() if "ratelimit" in k or k == "retry-after"},
        "limit_remaining": args.remaining,
        "limit_max": args.limit,
        "recommended_wait_seconds": wait,
        "note": "Honor the server's limit. Do not evade rate limiting.",
        "backoff_schedule": schedule,
    }
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    main()
