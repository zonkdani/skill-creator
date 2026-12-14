#!/usr/bin/env python3
"""Bounded retry execution with exponential backoff, jitter, and loop prevention.

Stdlib only. Every loop is bounded by max attempts AND a total time budget,
and aborts early when the identical failure signature repeats.
"""

import argparse
import json
import random
import shlex
import subprocess
import sys
import time

from diagnose import diagnose, normalize_signature


class RetryableError(Exception):
    """An error that may be retried; carries a category and raw message."""

    def __init__(self, category, message):
        super().__init__(message)
        self.category = category
        self.message = message


class MaxAttemptsExceeded(Exception):
    pass


class LoopPrevented(Exception):
    """Raised when the same failure signature repeats past the allowed streak."""

    def __init__(self, signature, streak):
        super().__init__(f"loop prevented: identical failure '{signature}' seen {streak} times")
        self.signature = signature
        self.streak = streak


class RetryPolicy:
    def __init__(self, max_attempts=5, base_delay=1.0, multiplier=2.0, max_delay=60.0,
                 jitter=0.25, max_total_seconds=300.0, max_same_failure_streak=3):
        if max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        if base_delay < 0 or max_delay < base_delay:
            raise ValueError("delays must satisfy 0 <= base_delay <= max_delay")
        self.max_attempts = int(max_attempts)
        self.base_delay = float(base_delay)
        self.multiplier = float(multiplier)
        self.max_delay = float(max_delay)
        self.jitter = float(jitter)
        self.max_total_seconds = float(max_total_seconds)
        self.max_same_failure_streak = int(max_same_failure_streak)

    def compute_backoff(self, attempt, rng=None):
        """Exponential backoff for a 0-based attempt index, capped, with jitter."""
        rng = rng or random
        delay = min(self.max_delay, self.base_delay * (self.multiplier ** attempt))
        spread = delay * self.jitter
        return max(0.0, delay - spread + (2 * spread * rng.random()))


def run_with_retry(fn, policy=None, sleep=time.sleep, clock=time.monotonic, rng=None):
    """Run fn(attempt) until it succeeds or the policy gives up.

    fn must raise RetryableError for failures that may be retried; any other
    exception propagates immediately. Returns fn's return value.
    Raises MaxAttemptsExceeded or LoopPrevented when bounds are hit.
    """
    policy = policy or RetryPolicy()
    rng = rng or random.Random()
    start = clock()
    streak_signature = None
    streak = 0
    last_error = None
    for attempt in range(policy.max_attempts):
        try:
            return fn(attempt)
        except RetryableError as exc:
            last_error = exc
            sig = normalize_signature(exc.message)
            if sig == streak_signature:
                streak += 1
            else:
                streak_signature = sig
                streak = 1
            if streak >= policy.max_same_failure_streak and attempt < policy.max_attempts - 1:
                raise LoopPrevented(sig, streak) from exc
            if attempt == policy.max_attempts - 1:
                break
            if clock() - start >= policy.max_total_seconds:
                break
            sleep(policy.compute_backoff(attempt, rng))
    raise MaxAttemptsExceeded(
        f"gave up after {policy.max_attempts} attempts; last error [{last_error.category}]: {last_error.message}"
    ) from last_error


def run_command_with_retry(command, policy=None, sleep=time.sleep, clock=time.monotonic, rng=None):
    """Run a shell command string with bounded retries based on its exit code.

    Returns (exit_code, stdout, stderr, attempts). Never raises for child
    failures; returns the final non-zero exit code instead.
    """
    policy = policy or RetryPolicy()
    rng = rng or random.Random()
    start = clock()
    streak_signature = None
    streak = 0
    attempts = 0
    while True:
        attempts += 1
        proc = subprocess.run(command, shell=True, capture_output=True, text=True)
        if proc.returncode == 0:
            return 0, proc.stdout, proc.stderr, attempts, "success"
        combined = (proc.stderr or "") + (proc.stdout or "")
        diag = diagnose(combined)
        sig = normalize_signature(combined)
        if sig == streak_signature:
            streak += 1
        else:
            streak_signature = sig
            streak = 1
        if (attempts >= policy.max_attempts
                or clock() - start >= policy.max_total_seconds
                or streak >= policy.max_same_failure_streak):
            return proc.returncode, proc.stdout, proc.stderr, attempts, diag["category"]
        sleep(policy.compute_backoff(attempts - 1, rng))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run a command with bounded retries and backoff.")
    parser.add_argument("--max-attempts", type=int, default=5)
    parser.add_argument("--base-delay", type=float, default=1.0)
    parser.add_argument("--max-delay", type=float, default=60.0)
    parser.add_argument("--max-total-seconds", type=float, default=300.0)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="Command after '--'")
    args = parser.parse_args(argv)

    command = " ".join(args.command)
    if command.startswith("--"):
        command = command[2:]
    if not command.strip():
        print("error: no command provided after '--'", file=sys.stderr)
        return 2

    policy = RetryPolicy(max_attempts=args.max_attempts, base_delay=args.base_delay,
                         max_delay=args.max_delay, max_total_seconds=args.max_total_seconds)
    exit_code, out, err, attempts, category = run_command_with_retry(command, policy)
    if args.json:
        print(json.dumps({"exit_code": exit_code, "attempts": attempts,
                          "category": category, "stdout": out, "stderr": err}, indent=2))
    else:
        sys.stdout.write(out)
        sys.stderr.write(err)
        print(f"[retry] exit={exit_code} attempts={attempts} category={category}", file=sys.stderr)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
