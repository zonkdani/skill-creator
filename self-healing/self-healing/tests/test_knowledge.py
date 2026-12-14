#!/usr/bin/env python3
"""Unit tests for scripts/knowledge.py."""

import json
import os
import sys
import tempfile
import unittest

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SKILL_ROOT, "scripts"))

import knowledge as kb  # noqa: E402


class TestKnowledge(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "knowledge.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_record_and_lookup(self):
        kb.record(self.path, "rate_limit:abc", "rate_limit", "backoff worked", success=True)
        kb.record(self.path, "rate_limit:abc", "rate_limit", "backoff worked", success=True)
        kb.record(self.path, "rate_limit:abc", "rate_limit", "backoff worked", success=False)
        results = kb.lookup(self.path, "rate_limit:abc")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["attempts"], 3)
        self.assertEqual(results[0]["successes"], 2)
        self.assertAlmostEqual(results[0]["success_rate"], 2 / 3, places=2)
        self.assertTrue(results[0]["proven"])

    def test_lookup_ranks_by_success_rate(self):
        kb.record(self.path, "sig:1", "unknown", "good fix", success=True)
        kb.record(self.path, "sig:1", "unknown", "good fix", success=True)
        kb.record(self.path, "sig:1", "unknown", "bad fix", success=False)
        results = kb.lookup(self.path, "sig:1")
        self.assertEqual(results[0]["solution"], "good fix")
        self.assertEqual(results[1]["solution"], "bad fix")
        self.assertFalse(results[1]["proven"])

    def test_lookup_empty(self):
        self.assertEqual(kb.lookup(self.path, "missing:sig"), [])

    def test_persistence_roundtrip(self):
        kb.record(self.path, "sig:x", "timeout", "raised timeout", success=True)
        with open(self.path, encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertEqual(data["version"], 1)
        self.assertEqual(len(data["entries"]), 1)
        again = kb.load_kb(self.path)
        self.assertEqual(again["entries"][0]["solution"], "raised timeout")

    def test_record_requires_fields(self):
        with self.assertRaises(ValueError):
            kb.record(self.path, "", "x", "y", True)
        with self.assertRaises(ValueError):
            kb.record(self.path, "s", "x", "", True)

    def test_stats(self):
        kb.record(self.path, "s1", "timeout", "a", success=True)
        kb.record(self.path, "s2", "network_error", "b", success=False)
        stats = kb.stats(self.path)
        self.assertEqual(stats["entries"], 2)
        self.assertEqual(stats["proven"], 1)
        self.assertEqual(stats["total_attempts"], 2)
        self.assertEqual(stats["total_successes"], 1)
        self.assertEqual(sorted(stats["categories"]), ["network_error", "timeout"])

    def test_long_hex_like_key_material_is_normalized_away(self):
        import diagnose
        key_like = "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6"
        sig = diagnose.signature_for("api_error", "401 unauthorized for key " + key_like)
        kb.record(self.path, sig, "api_error", "checked credential presence", success=False)
        with open(self.path, encoding="utf-8") as fh:
            raw = fh.read()
        self.assertNotIn(key_like, raw)


if __name__ == "__main__":
    unittest.main()
