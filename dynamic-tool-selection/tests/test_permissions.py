#!/usr/bin/env python3
"""Tests for permission-aware execution and security policy enforcement."""

import unittest

from helpers import TempDirCase  # noqa: F401

from permissions import ApprovalRequired, PermissionDenied, Policy


class TestPermissions(unittest.TestCase):
    def test_denied_exact_tool(self):
        p = Policy({"denied_tools": ["cli:rm"]})
        self.assertTrue(p.is_denied("cli:rm"))
        with self.assertRaises(PermissionDenied):
            p.check("cli:rm", "execute")

    def test_denied_prefix_glob(self):
        p = Policy({"denied_prefixes": ["mcp:prod-*"]})
        self.assertTrue(p.is_denied("mcp:prod-db"))
        self.assertFalse(p.is_denied("mcp:dev-db"))

    def test_approval_required_fails_closed(self):
        p = Policy({"approval_required": ["cli:git push"]})
        with self.assertRaises(ApprovalRequired):
            p.check("cli:git", "push")
        self.assertTrue(p.check("cli:git", "push", approved=True))
        self.assertTrue(p.check("cli:git", "status"))

    def test_default_policy_allows(self):
        p = Policy()
        self.assertTrue(p.check("cli:git", "status"))

    def test_max_parallel_bounded(self):
        self.assertEqual(Policy({"max_parallel": 2}).max_parallel, 2)
        self.assertEqual(Policy({"max_parallel": 0}).max_parallel, 1)
        self.assertEqual(Policy({"max_parallel": "junk"}).max_parallel, 4)
