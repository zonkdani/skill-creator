#!/usr/bin/env python3
"""Bounded retry execution with exponential backoff, jitter, and loop prevention.

Stdlib only. Every loop is bounded by max attempts AND a total time budget,
and aborts early when the identical failure signature repeats.
"""

import argparse
import json
import os
import random
import shlex
import signal
import subprocess
import threading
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
                 jitter=0.25, max_total_seconds=300.0, max_same_failure_streak=3,
                 max_output_bytes=1_000_000):
        if max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        if base_delay < 0 or max_delay < base_delay:
            raise ValueError("delays must satisfy 0 <= base_delay <= max_delay")
        if max_total_seconds <= 0:
            raise ValueError("max_total_seconds must be > 0")
        if max_output_bytes < 1:
            raise ValueError("max_output_bytes must be >= 1")
        self.max_attempts = int(max_attempts)
        self.base_delay = float(base_delay)
        self.multiplier = float(multiplier)
        self.max_delay = float(max_delay)
        self.jitter = float(jitter)
        self.max_total_seconds = float(max_total_seconds)
        self.max_same_failure_streak = int(max_same_failure_streak)
        self.max_output_bytes = int(max_output_bytes)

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
            remaining = policy.max_total_seconds - (clock() - start)
            if remaining <= 0:
                break
            sleep(min(policy.compute_backoff(attempt, rng), remaining))
    raise MaxAttemptsExceeded(
        f"gave up after {policy.max_attempts} attempts; last error [{last_error.category}]: {last_error.message}"
    ) from last_error


def _drain_capped(stream, cap, sink):
    kept = 0
    while True:
        chunk = stream.read(65536)
        if not chunk:
            break
        if kept < cap:
            sink.append(chunk[:cap - kept])
            kept += min(len(chunk), cap - kept)
    stream.close()


def _run_bounded(command, timeout, max_output_bytes):
    """Run command with a hard timeout and capped captured output.

    Returns (returncode, stdout, stderr, timed_out). On timeout the whole
    process group is killed so grandchildren cannot outlive the budget.
    Output beyond max_output_bytes per stream is drained and discarded.
    """
    proc = subprocess.Popen(command, shell=True, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, start_new_session=True)
    out_parts, err_parts = [], []
    threads = [threading.Thread(target=_drain_capped, args=(proc.stdout, max_output_bytes, out_parts), daemon=True),
               threading.Thread(target=_drain_capped, args=(proc.stderr, max_output_bytes, err_parts), daemon=True)]
    for t in threads:
        t.start()
    timed_out = False
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            proc.kill()
        proc.wait()
    for t in threads:
        t.join(timeout=5)
    out = b"".join(out_parts).decode("utf-8", "replace")
    err = b"".join(err_parts).decode("utf-8", "replace")
    if len(out.encode()) >= max_output_bytes:
        out += "\n[retry] stdout truncated"
    if len(err.encode()) >= max_output_bytes:
        err += "\n[retry] stderr truncated"
    return (124 if timed_out else proc.returncode), out, err, timed_out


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
        remaining = policy.max_total_seconds - (clock() - start)
        if remaining <= 0 and attempts:
            return 124, "", "[retry] total time budget exhausted", attempts, "timeout"
        attempts += 1
        returncode, stdout, stderr, timed_out = _run_bounded(
            command, max(remaining, 0.001), policy.max_output_bytes)
        if returncode == 0:
            return 0, stdout, stderr, attempts, "success"
        combined = stderr + stdout
        diag = diagnose(combined)
        sig = normalize_signature(combined)
        if sig == streak_signature:
            streak += 1
        else:
            streak_signature = sig
            streak = 1
        if (timed_out or attempts >= policy.max_attempts
                or clock() - start >= policy.max_total_seconds
                or streak >= policy.max_same_failure_streak):
            return returncode, stdout, stderr, attempts, ("timeout" if timed_out else diag["category"])
        remaining = policy.max_total_seconds - (clock() - start)
        if remaining <= 0:
            return returncode, stdout, stderr, attempts, diag["category"]
        sleep(min(policy.compute_backoff(attempts - 1, rng), remaining))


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
