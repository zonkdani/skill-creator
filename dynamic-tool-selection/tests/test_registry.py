#!/usr/bin/env python3
"""Tests for the capability registry."""

import os
import unittest

from helpers import TempDirCase, cli_cap, write_json

import registry


class TestRegistry(TempDirCase, unittest.TestCase):
    def test_validate_good_registry(self):
        reg = registry.empty_registry()
        registry.upsert_capability(reg, cli_cap("git", "/usr/bin/git"))
        self.assertEqual(registry.validate_registry(reg), [])

    def test_validate_rejects_bad_kind(self):
        reg = registry.empty_registry()
        cap = cli_cap("x", "/bin/x")
        cap["kind"] = "alien"
        with self.assertRaises(ValueError):
            registry.upsert_capability(reg, cap)

    def test_validate_rejects_duplicate_ids(self):
        reg = registry.empty_registry()
        registry.upsert_capability(reg, cli_cap("git", "/usr/bin/git"))
        reg["capabilities"].append(cli_cap("git", "/other/git"))
        errors = registry.validate_registry(reg)
        self.assertTrue(any("duplicate" in e for e in errors))

    def test_upsert_replaces_existing(self):
        reg = registry.empty_registry()
        registry.upsert_capability(reg, cli_cap("git", "/usr/bin/git", tokens=100))
        registry.upsert_capability(reg, cli_cap("git", "/usr/bin/git", tokens=200))
        self.assertEqual(len(reg["capabilities"]), 1)
        self.assertEqual(reg["capabilities"][0]["cost"]["tokens"], 200)

    def test_save_and_load_roundtrip(self):
        reg = registry.empty_registry()
        registry.upsert_capability(reg, cli_cap("jq", "/usr/bin/jq"))
        path = os.path.join(self.dir, "state", "registry.json")
        registry.save_registry(path, reg)
        loaded = registry.load_registry(path)
        self.assertEqual(loaded["capabilities"][0]["id"], "cli:jq")

    def test_load_rejects_invalid(self):
        path = write_json(os.path.join(self.dir, "bad.json"), {"schema_version": 99, "capabilities": []})
        with self.assertRaises(ValueError):
            registry.load_registry(path)

    def test_find_capabilities_filters(self):
        reg = registry.empty_registry()
        registry.upsert_capability(reg, cli_cap("git", "/usr/bin/git", keywords=["git", "commit"], categories=["git"]))
        registry.upsert_capability(reg, cli_cap("jq", "/usr/bin/jq", keywords=["jq", "json"], categories=["data"]))
        self.assertEqual(len(registry.find_capabilities(reg, categories=["git"])), 1)
        self.assertEqual(len(registry.find_capabilities(reg, keywords=["json"])), 1)
        self.assertEqual(len(registry.find_capabilities(reg)), 2)
