#!/usr/bin/env python3
"""Tests for context-aware tool ranking and selection."""

import os
import unittest

from helpers import TempDirCase, cli_cap

import registry
from metrics import MetricsStore
from permissions import Policy
from selector import rank_candidates, select_tool, fallback_for


def make_reg(self):
    reg = registry.empty_registry()
    bin_dir = os.path.join(self.dir, "bin")
    os.makedirs(bin_dir, exist_ok=True)
    registry.upsert_capability(reg, cli_cap("git", os.path.join(bin_dir, "git"), keywords=["git", "commit", "repo"], categories=["git"], tokens=100))
    registry.upsert_capability(reg, cli_cap("webcheck", os.path.join(bin_dir, "webcheck"), keywords=["web", "scrape", "uptime"], categories=["web"], tokens=300))
    registry.upsert_capability(reg, cli_cap("researcher", os.path.join(bin_dir, "researcher"), keywords=["research", "vulnerability", "bug bounty"], categories=["research"], tokens=2000))
    return reg


class TestSelect(TempDirCase, unittest.TestCase):
    def test_capability_match_drives_ranking(self):
        reg = make_reg(self)
        sel = select_tool("scrape website uptime with the web tool", reg)
        self.assertEqual(sel["chosen"]["tool_id"], "cli:webcheck")
        self.assertIn("cli:git", sel["fallbacks"])

    def test_research_task_picks_researcher(self):
        reg = make_reg(self)
        sel = select_tool("bug bounty vulnerability research", reg)
        self.assertEqual(sel["chosen"]["tool_id"], "cli:researcher")

    def test_metrics_reliability_changes_ranking(self):
        reg = registry.empty_registry()
        bin_dir = os.path.join(self.dir, "bin")
        os.makedirs(bin_dir, exist_ok=True)
        registry.upsert_capability(reg, cli_cap("alpha", os.path.join(bin_dir, "alpha"), keywords=["web", "scrape"], categories=["web"]))
        registry.upsert_capability(reg, cli_cap("beta", os.path.join(bin_dir, "beta"), keywords=["web", "scrape"], categories=["web"]))
        metrics = MetricsStore(os.path.join(self.dir, "metrics.json"))
        for _ in range(10):
            metrics.record("cli:alpha", success=False, latency=5.0, error="boom")
        for _ in range(10):
            metrics.record("cli:beta", success=True, latency=0.1)
        sel = select_tool("web scrape", reg, metrics)
        scores = {r["tool_id"]: r["score"] for r in sel["ranked"]}
        self.assertGreater(scores["cli:beta"], scores["cli:alpha"])
        self.assertEqual(sel["chosen"]["tool_id"], "cli:beta")

    def test_token_budget_filters_expensive_tools(self):
        reg = make_reg(self)
        sel = select_tool("bug bounty vulnerability research", reg, token_budget=1000)
        ids = [r["tool_id"] for r in sel["ranked"]]
        self.assertNotIn("cli:researcher", ids)  # costs 2000 tokens

    def test_denied_tools_excluded_from_ranking_and_fallback(self):
        reg = make_reg(self)
        policy = Policy({"denied_tools": ["cli:webcheck"]})
        sel = select_tool("web scrape uptime", reg, policy=policy)
        ids = [r["tool_id"] for r in sel["ranked"]]
        self.assertNotIn("cli:webcheck", ids)
        self.assertNotIn("cli:webcheck", sel["fallbacks"])

    def test_fallback_never_returns_denied_tool(self):
        reg = make_reg(self)
        policy = Policy({"denied_tools": ["cli:webcheck", "cli:git"]})
        nxt = fallback_for(reg, "cli:webcheck", "web scrape uptime", policy=policy)
        self.assertNotIn(nxt, {"cli:webcheck", "cli:git"})

    def test_fallback_excludes_failed_tool(self):
        reg = make_reg(self)
        nxt = fallback_for(reg, "cli:researcher", "bug bounty research", exclude=[])
        self.assertNotEqual(nxt, "cli:researcher")

    def test_rank_candidates_sorted_desc(self):
        reg = make_reg(self)
        ranked = rank_candidates(reg["capabilities"], "git commit repo")
        scores = [r["score"] for r in ranked]
        self.assertEqual(scores, sorted(scores, reverse=True))
