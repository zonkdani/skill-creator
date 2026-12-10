#!/usr/bin/env python3
"""Measure connection stability with a small number of spaced probes.

Performs up to --count (default 5, hard max 20) single GET requests spaced
--interval seconds apart, recording status and latency. Stops immediately if
a 429 is received and reports the Retry-After wait. Read-only and low-volume
by design. Standard library only.
"""

import argparse
import json
import sys
import time
import urllib.error
import urllib.request


def probe(url, timeout=10):
    req = urllib.request.Request(url, headers={"User-Agent": "web-reliability/1.0 (stability probe)"})
    start = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, round(time.time() - start, 3), dict(resp.headers)
    except urllib.error.HTTPError as exc:
        return exc.code, round(time.time() - start, 3), dict(exc.headers)
    except Exception as exc:
        return None, round(time.time() - start, 3), {"error": str(exc)}


def main():
    p = argparse.ArgumentParser(description="Low-volume connection stability probe")
    p.add_argument("url")
    p.add_argument("--count", type=int, default=5)
    p.add_argument("--interval", type=float, default=2.0)
    args = p.parse_args()
    if not args.url.startswith(("http://", "https://")):
        args.url = "https://" + args.url
    count = max(1, min(args.count, 20))

    results = []
    stopped = None
    for i in range(count):
        status, elapsed, headers = probe(args.url)
        entry = {"attempt": i + 1, "status": status, "latency_s": elapsed}
        results.append(entry)
        if status == 429:
            stopped = {"reason": "429 rate limited", "retry_after": headers.get("Retry-After")}
            break
        if i < count - 1 and stopped is None:
            time.sleep(max(0.0, args.interval))

    latencies = [r["latency_s"] for r in results if r["status"] is not None]
    statuses = [r["status"] for r in results]
    ok = sum(1 for s in statuses if s is not None and s < 400)
    stats = {
        "probes": len(results),
        "success_rate": round(ok / len(results), 3) if results else 0,
        "min_latency_s": min(latencies) if latencies else None,
        "max_latency_s": max(latencies) if latencies else None,
        "avg_latency_s": round(sum(latencies) / len(latencies), 3) if latencies else None,
        "jitter_s": round(max(latencies) - min(latencies), 3) if len(latencies) > 1 else 0,
    }
    out = {"url": args.url, "stats": stats, "results": results,
           "stopped_early": stopped,
           "note": "Low-volume diagnostic. Stops on 429; honor Retry-After."}
    print(json.dumps(out, indent=2))
    return 0 if stats["success_rate"] > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
