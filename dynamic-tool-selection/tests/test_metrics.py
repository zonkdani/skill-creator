#!/usr/bin/env python3
"""Tests for persistent metrics and workflow history."""

import os
import unittest

from helpers import TempDirCase

from metrics import MetricsStore


class TestMetrics(TempDirCase, unittest.TestCase):
    def test_reliability_default_half(self):
        m = MetricsStore(os.path.join(self.dir, "metrics.json"))
        self.assertEqual(m.reliability("cli:x"), 0.5)
        self.assertIsNone(m.avg_latency("cli:x"))

    def test_record_updates_reliability(self):
        m = MetricsStore(os.path.join(self.dir, "metrics.json"))
        for _ in range(3):
            m.record("cli:x", success=True, latency=2.0)
        m.record("cli:x", success=False, latency=4.0, error="boom")
        self.assertAlmostEqual(m.reliability("cli:x"), 4 / 6)
        self.assertAlmostEqual(m.avg_latency("cli:x"), 2.5)
        self.assertEqual(m.calls("cli:x"), 4)

    def test_persistence_across_instances(self):
        path = os.path.join(self.dir, "metrics.json")
        m = MetricsStore(path)
        m.record("cli:x", success=True, latency=1.0)
        m2 = MetricsStore(path)
        self.assertEqual(m2.calls("cli:x"), 1)

    def test_workflow_history(self):
        m = MetricsStore(os.path.join(self.dir, "metrics.json"))
        m.record_workflow("run1", "success", 3, 1.2)
        m.record_workflow("run2", "failed", 3, 0.4, error="x")
        hist = m.history()
        self.assertEqual(hist[0]["run_id"], "run2")  # most recent first
        self.assertEqual(hist[1]["status"], "success")
