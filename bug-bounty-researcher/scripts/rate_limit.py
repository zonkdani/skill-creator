#!/usr/bin/env python3
"""Per-target token-bucket rate limiter with a persistent JSON state file.

Configure with the program's published limits, e.g. capacity 30 with refill
0.5 tokens/second (30 requests per minute). `consume` exits 0 and deducts a
token when the request is allowed, exit 1 when it must be delayed/dropped.
"""

import argparse
import json
import os
import sys
import time


def load_state(path):
    if not os.path.exists(path):
        return {"buckets": {}}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def save_state(path, state):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2)
    os.replace(tmp, path)


def refill(bucket, capacity, per_second, now):
    tokens = float(bucket.get("tokens", capacity))
    updated = float(bucket.get("updated", now))
    tokens = min(capacity, tokens + (now - updated) * per_second)
    return tokens, now


def consume(state, target, capacity, per_second, now=None):
    now = now if now is not None else time.time()
    buckets = state.setdefault("buckets", {})
    bucket = buckets.get(target, {"tokens": capacity, "updated": now})
    tokens, stamp = refill(bucket, capacity, per_second, now)
    if tokens >= 1.0:
        buckets[target] = {"tokens": tokens - 1.0, "updated": stamp}
        return True, tokens - 1.0
    buckets[target] = {"tokens": tokens, "updated": stamp}
    return False, tokens


def main():
    parser = argparse.ArgumentParser(description="Token-bucket rate limiter for bug bounty programs.")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("consume", help="Try to spend one request token for a target")
    p.add_argument("--state", required=True)
    p.add_argument("--target", required=True)
    p.add_argument("--capacity", type=float, required=True, help="Bucket capacity (max burst)")
    p.add_argument("--per-second", type=float, required=True, help="Sustained refill rate")
    p = sub.add_parser("status", help="Show current bucket levels")
    p.add_argument("--state", required=True)
    args = parser.parse_args()

    state = load_state(args.state)
    if args.command == "status":
        print(json.dumps(state.get("buckets", {}), indent=2))
        return 0
    allowed, remaining = consume(state, args.target, args.capacity, args.per_second)
    save_state(args.state, state)
    if allowed:
        print(f"ALLOWED: {remaining:.2f} tokens remaining for {args.target}")
        return 0
    print(f"RATE-LIMITED: {args.target} bucket has {remaining:.2f} tokens; wait before retrying", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
