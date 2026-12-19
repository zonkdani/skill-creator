#!/usr/bin/env python3
"""Unit tests for scripts/retry.py."""

import os
import random
import sys
import unittest

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SKILL_ROOT, "scripts"))

import retry  # noqa: E402


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def make_sleep(clock):
    def _sleep(seconds):
        clock.t += seconds
    return _sleep


class TestBackoff(unittest.TestCase):
    def test_backoff_grows_exponentially_and_caps(self):
        policy = retry.RetryPolicy(base_delay=1.0, multiplier=2.0, max_delay=8.0, jitter=0.0)
        rng = random.Random(0)
        self.assertAlmostEqual(policy.compute_backoff(0, rng), 1.0)
        self.assertAlmostEqual(policy.compute_backoff(1, rng), 2.0)
        self.assertAlmostEqual(policy.compute_backoff(2, rng), 4.0)
        self.assertAlmostEqual(policy.compute_backoff(10, rng), 8.0)

    def test_backoff_jitter_within_bounds(self):
        policy = retry.RetryPolicy(base_delay=4.0, multiplier=2.0, max_delay=60.0, jitter=0.25)
        rng = random.Random(42)
        for attempt in range(5):
            delay = policy.compute_backoff(attempt, rng)
            base = min(60.0, 4.0 * (2.0 ** attempt))
            self.assertGreaterEqual(delay, base * 0.75)
            self.assertLessEqual(delay, base * 1.25)

    def test_policy_validation(self):
        with self.assertRaises(ValueError):
            retry.RetryPolicy(max_attempts=0)
        with self.assertRaises(ValueError):
            retry.RetryPolicy(base_delay=10.0, max_delay=5.0)


class TestRunWithRetry(unittest.TestCase):
    def test_success_first_try(self):
        clock = FakeClock()
        calls = []

        def fn(attempt):
            calls.append(attempt)
            return "ok"

        result = retry.run_with_retry(fn, retry.RetryPolicy(), sleep=make_sleep(clock), clock=clock)
        self.assertEqual(result, "ok")
        self.assertEqual(calls, [0])

    def test_success_after_failures(self):
        clock = FakeClock()
        calls = []

        def fn(attempt):
            calls.append(attempt)
            if attempt < 2:
                raise retry.RetryableError("network_error", "connection refused")
            return "ok"

        result = retry.run_with_retry(fn, retry.RetryPolicy(max_attempts=5, base_delay=0.1),
                                      sleep=make_sleep(clock), clock=clock)
        self.assertEqual(result, "ok")
        self.assertEqual(len(calls), 3)

    def test_max_attempts_exceeded(self):
        clock = FakeClock()

        def fn(attempt):
            raise retry.RetryableError("api_error", "400 bad request %d" % attempt)

        with self.assertRaises(retry.MaxAttemptsExceeded):
            retry.run_with_retry(fn, retry.RetryPolicy(max_attempts=3, base_delay=0.01,
                                                       max_same_failure_streak=99),
                                 sleep=make_sleep(clock), clock=clock)

    def test_loop_prevention_on_repeated_identical_failure(self):
        clock = FakeClock()
        calls = []

        def fn(attempt):
            calls.append(attempt)
            raise retry.RetryableError("config_error", "same deterministic failure")

        with self.assertRaises(retry.LoopPrevented) as ctx:
            retry.run_with_retry(fn, retry.RetryPolicy(max_attempts=10, base_delay=0.01,
                                                       max_same_failure_streak=3),
                                 sleep=make_sleep(clock), clock=clock)
        self.assertEqual(len(calls), 3)
        self.assertIn("loop prevented", str(ctx.exception))

    def test_non_retryable_exception_propagates_immediately(self):
        def fn(attempt):
            raise KeyError("nope")

        with self.assertRaises(KeyError):
            retry.run_with_retry(fn, retry.RetryPolicy())

    def test_total_time_budget(self):
        clock = FakeClock()
        policy = retry.RetryPolicy(max_attempts=100, base_delay=5.0, max_delay=30.0,
                                   max_total_seconds=10.0, max_same_failure_streak=1000)
        calls = []

        def fn(attempt):
            calls.append(attempt)
            raise retry.RetryableError("timeout", "slow %d" % attempt)

        with self.assertRaises(retry.MaxAttemptsExceeded):
            retry.run_with_retry(fn, policy, sleep=make_sleep(clock), clock=clock)
        self.assertLess(len(calls), 100)
        self.assertGreaterEqual(clock.t, 10.0)


class TestRunCommandWithRetry(unittest.TestCase):
    def test_successful_command(self):
        code, out, err, attempts, category = retry.run_command_with_retry(
            "echo hello", retry.RetryPolicy(base_delay=0.01))
        self.assertEqual(code, 0)
        self.assertIn("hello", out)
        self.assertEqual(attempts, 1)
        self.assertEqual(category, "success")

    def test_failing_command_bounded(self):
        code, out, err, attempts, category = retry.run_command_with_retry(
            "exit 3", retry.RetryPolicy(max_attempts=3, base_delay=0.01, max_same_failure_streak=100))
        self.assertEqual(code, 3)
        self.assertEqual(attempts, 3)

    def test_eventually_succeeding_command(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            marker = os.path.join(td, "count")
            cmd = ("c=$(cat %s 2>/dev/null || echo 0); c=$((c+1)); echo $c > %s; "
                   "[ $c -ge 2 ]" % (marker, marker))
            code, out, err, attempts, category = retry.run_command_with_retry(
                cmd, retry.RetryPolicy(max_attempts=5, base_delay=0.01))
            self.assertEqual(code, 0)
            self.assertGreaterEqual(attempts, 2)


if __name__ == "__main__":
    unittest.main()


class TestHardBudget(unittest.TestCase):
    """Regression: max_total_seconds is a hard bound (audit 2026-12-19)."""

    def test_hanging_child_is_killed_at_budget(self):
        import time as _time
        policy = retry.RetryPolicy(max_attempts=3, base_delay=0.01, max_delay=0.01,
                                   max_total_seconds=0.5, max_same_failure_streak=100)
        start = _time.monotonic()
        code, out, err, attempts, category = retry.run_command_with_retry(
            "sleep 30", policy)
        elapsed = _time.monotonic() - start
        self.assertLess(elapsed, 5)
        self.assertEqual(code, 124)
        self.assertEqual(category, "timeout")
        self.assertEqual(attempts, 1)

    def test_output_is_capped(self):
        policy = retry.RetryPolicy(max_attempts=1, max_total_seconds=10,
                                   max_output_bytes=1000)
        code, out, err, attempts, category = retry.run_command_with_retry(
            "python3 -c \"print('x' * 100000)\"", policy)
        self.assertEqual(code, 0)
        self.assertLess(len(out), 2000)
        self.assertIn("truncated", out)

    def test_nonpositive_budget_rejected(self):
        with self.assertRaises(ValueError):
            retry.RetryPolicy(max_total_seconds=0)
