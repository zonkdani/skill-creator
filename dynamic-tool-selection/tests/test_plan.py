#!/usr/bin/env python3
"""Tests for workflow planning: validation, cycle detection, levels, auto-plan."""

import unittest

from helpers import TempDirCase, cli_cap  # noqa: F401

import plan
import registry
from permissions import Policy


def wf(steps):
    return {"name": "t", "steps": steps}


class TestPlan(unittest.TestCase):
    def test_validate_ok(self):
        w = wf([
            {"id": "a", "command": ["echo", "a"]},
            {"id": "b", "command": ["echo", "b"], "depends_on": ["a"]},
        ])
        self.assertEqual(plan.validate_workflow(w), [])

    def test_validate_unknown_dependency(self):
        w = wf([{"id": "a", "command": ["echo"], "depends_on": ["ghost"]}])
        errors = plan.validate_workflow(w)
        self.assertTrue(any("unknown dependency" in e for e in errors))

    def test_validate_missing_tool_and_command(self):
        w = wf([{"id": "a"}])
        errors = plan.validate_workflow(w)
        self.assertTrue(any("needs 'tool' or 'command'" in e for e in errors))

    def test_cycle_detection_raises(self):
        w = wf([
            {"id": "a", "command": ["echo"], "depends_on": ["b"]},
            {"id": "b", "command": ["echo"], "depends_on": ["a"]},
        ])
        errors = plan.validate_workflow(w)
        self.assertTrue(any("circular dependency" in e for e in errors))
        with self.assertRaises(plan.PlanError):
            plan.topo_levels(w["steps"])

    def test_self_cycle(self):
        with self.assertRaises(plan.PlanError):
            plan.detect_cycles([{"id": "a", "depends_on": ["a"]}])

    def test_topo_levels_parallel_groups(self):
        steps = [
            {"id": "a", "command": ["echo"]},
            {"id": "b", "command": ["echo"]},
            {"id": "c", "command": ["echo"], "depends_on": ["a", "b"]},
            {"id": "d", "command": ["echo"], "depends_on": ["c"]},
        ]
        levels = plan.topo_levels(steps)
        self.assertEqual(levels, [["a", "b"], ["c"], ["d"]])


class TestAutoPlan(TempDirCase, unittest.TestCase):
    def test_auto_plan_chains_categories(self):
        reg = registry.empty_registry()
        registry.upsert_capability(reg, cli_cap("researcher", "/bin/r", keywords=["research", "vulnerability"], categories=["research"]))
        registry.upsert_capability(reg, cli_cap("writer", "/bin/w", keywords=["write", "report", "docs"], categories=["creative"]))
        w = plan.plan_workflow("research vulnerabilities then write a report", reg, policy=Policy())
        self.assertEqual(len(w["steps"]), 2)
        self.assertEqual(w["steps"][0]["depends_on"], [])
        self.assertEqual(w["steps"][1]["depends_on"], [w["steps"][0]["id"]])
        levels = plan.topo_levels(w["steps"])
        self.assertEqual(len(levels), 2)

    def test_auto_plan_respects_denied_policy(self):
        reg = registry.empty_registry()
        registry.upsert_capability(reg, cli_cap("researcher", "/bin/r", keywords=["research"], categories=["research"]))
        policy = Policy({"denied_tools": ["cli:researcher"]})
        with self.assertRaises(plan.PlanError):
            plan.plan_workflow("do some research", reg, policy=policy)
