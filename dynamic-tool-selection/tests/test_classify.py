#!/usr/bin/env python3
"""Tests for task classification."""

import unittest

from helpers import TempDirCase  # noqa: F401  (ensures sys.path)

import classify


class TestClassify(unittest.TestCase):
    def test_research_task(self):
        cats = classify.classify("research bug bounty vulnerabilities in the target scope")
        self.assertEqual(cats[0][0], "research")

    def test_web_task(self):
        cats = classify.classify("scrape this website and check uptime reliability")
        self.assertEqual(cats[0][0], "web")

    def test_git_task(self):
        cats = classify.classify("create a branch and open a pull request")
        self.assertEqual(cats[0][0], "git")

    def test_network_task(self):
        cats = classify.classify("diagnose network latency and dns connectivity")
        self.assertEqual(cats[0][0], "network")

    def test_skill_mgmt_task(self):
        cats = classify.classify("create and validate a new skill package")
        self.assertEqual(cats[0][0], "skill-mgmt")

    def test_empty_task(self):
        self.assertEqual(classify.classify(""), [])

    def test_required_capabilities_ordered(self):
        caps = classify.required_capabilities("fix the flaky web scraper with retry fallback")
        self.assertIn("web", caps)
        self.assertIn("reliability", caps)
