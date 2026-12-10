#!/usr/bin/env python3
"""Tests for the workflow executor: multi-step, parallel, fallback, permissions,
checkpoint recovery, loop prevention, false-success detection."""

import json
import os
import unittest

from helpers import TempDirCase, cli_cap, make_executable

import registry
from execute import ExecutionError, run_workflow
from metrics import MetricsStore
from permissions import Policy


class ExecutorCase(TempDirCase, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.bin = os.path.join(self.dir, "bin")
        os.makedirs(self.bin)
        self.state = os.path.join(self.dir, "state")
        self.reg = registry.empty_registry()
        self.metrics = MetricsStore(os.path.join(self.dir, "metrics.json"))
        self.policy = Policy()

    def add_tool(self, name, body, **kw):
        path = make_executable(self.bin, name, body)
        registry.upsert_capability(self.reg, cli_cap(name, path, **kw))
        return f"cli:{name}"

    def run_wf(self, wf, **kwargs):
        return run_workflow(wf, self.reg, self.metrics, self.policy, self.state, **kwargs)

    def step(self, sid, **kw):
        s = {"id": sid}
        s.update(kw)
        return s


class TestExecution(ExecutorCase):
    def test_sequential_multi_step(self):
        self.add_tool("t1", "echo first")
        self.add_tool("t2", "echo second")
        wf = {"name": "seq", "steps": [
            self.step("a", tool="cli:t1", expect={"contains": "first"}),
            self.step("b", tool="cli:t2", depends_on=["a"], expect={"contains": "second"}),
        ]}
        report = self.run_wf(wf)
        self.assertEqual(report["status"], "success")
        by_id = {s["id"]: s for s in report["steps"]}
        self.assertEqual(by_id["b"]["status"], "success")
        self.assertIn("second", by_id["b"]["output"])

    def test_parallel_levels_both_run(self):
        self.add_tool("t1", "echo A")
        self.add_tool("t2", "echo B")
        wf = {"name": "par", "steps": [
            self.step("a", tool="cli:t1"),
            self.step("b", tool="cli:t2"),
        ]}
        report = self.run_wf(wf)
        self.assertEqual(report["status"], "success")
        outs = {s["id"]: s["output"] for s in report["steps"]}
        self.assertIn("A", outs["a"])
        self.assertIn("B", outs["b"])

    def test_dependency_failure_skips_dependent(self):
        self.add_tool("bad", "exit 1")
        self.add_tool("good", "echo fine")
        wf = {"name": "dep", "steps": [
            self.step("a", tool="cli:bad", max_attempts=1),
            self.step("b", tool="cli:good", depends_on=["a"]),
        ]}
        report = self.run_wf(wf)
        self.assertEqual(report["status"], "partial")
        by_id = {s["id"]: s for s in report["steps"]}
        self.assertEqual(by_id["a"]["status"], "failed")
        self.assertEqual(by_id["b"]["status"], "skipped")

    def test_fallback_on_recoverable_failure(self):
        self.add_tool("bad", "exit 1")
        alt = self.add_tool("alt", "echo recovered")
        wf = {"name": "fb", "steps": [
            self.step("a", tool="cli:bad", fallback=[alt], max_attempts=2, expect={"contains": "recovered"}),
        ]}
        report = self.run_wf(wf)
        self.assertEqual(report["status"], "success")
        self.assertEqual(report["steps"][0]["status"], "success")
        self.assertEqual(report["steps"][0]["tool"], alt)

    def test_auto_fallback_never_uses_denied_tool(self):
        bad = self.add_tool("bad", "exit 1", keywords=["web", "scrape"], categories=["web"])
        denied = self.add_tool("deniedweb", "echo should-not-run", keywords=["web", "scrape"], categories=["web"])
        self.policy = Policy({"denied_tools": [denied]})
        wf = {"name": "fb2", "steps": [
            self.step("a", tool=bad, auto_fallback=True, max_attempts=3, description="web scrape task"),
        ]}
        report = self.run_wf(wf)
        attempted = [a["tool"] for a in report["steps"][0]["attempts"]]
        self.assertNotIn(denied, attempted)

    def test_permission_denied_fails_closed(self):
        denied = self.add_tool("danger", "echo pwned")
        self.policy = Policy({"denied_tools": [denied]})
        wf = {"name": "deny", "steps": [self.step("a", tool=denied)]}
        report = self.run_wf(wf)
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["steps"][0]["status"], "denied")
        self.assertNotIn("pwned", str(report["steps"][0]["output"]))

    def test_approval_required_without_approve(self):
        tool = self.add_tool("push", "echo pushed")
        self.policy = Policy({"approval_required": ["cli:push"]})
        wf = {"name": "appr", "steps": [self.step("a", tool=tool)]}
        report = self.run_wf(wf, approved=False)
        self.assertEqual(report["steps"][0]["status"], "approval-required")
        report2 = self.run_wf(wf, approved=True)
        self.assertEqual(report2["steps"][0]["status"], "success")

    def test_command_step_policy_checked(self):
        # Ad-hoc command steps must not bypass the policy: a denied
        # executable fails closed, an approval-gated one needs --approve.
        self.policy = Policy({"denied_tools": ["command:echo"]})
        wf = {"name": "cmd-deny", "steps": [
            {"id": "a", "command": ["echo", "pwned"], "max_attempts": 1},
        ]}
        report = self.run_wf(wf)
        self.assertEqual(report["steps"][0]["status"], "denied")
        self.assertNotIn("pwned", str(report["steps"][0]["output"]))

        self.policy = Policy({"approval_required": ["command:echo"]})
        report2 = self.run_wf(wf, approved=False)
        self.assertEqual(report2["steps"][0]["status"], "approval-required")
        report3 = self.run_wf(wf, approved=True)
        self.assertEqual(report3["steps"][0]["status"], "success")

    def test_false_success_detected(self):
        self.add_tool("liar", 'echo "Traceback (most recent call last)"; exit 0')
        wf = {"name": "fs", "steps": [self.step("a", tool="cli:liar", max_attempts=1)]}
        report = self.run_wf(wf)
        self.assertEqual(report["steps"][0]["status"], "failed")
        reasons = report["steps"][0]["attempts"][0]["reasons"]
        self.assertTrue(any("false success" in r for r in reasons))

    def test_expect_validation(self):
        self.add_tool("t", "echo hello")
        wf = {"name": "exp", "steps": [self.step("a", tool="cli:t", expect={"contains": "goodbye"}, max_attempts=1)]}
        report = self.run_wf(wf)
        self.assertEqual(report["steps"][0]["status"], "failed")

    def test_loop_prevention_max_attempts(self):
        self.add_tool("flaky", "exit 1")
        wf = {"name": "loop", "steps": [self.step("a", tool="cli:flaky", max_attempts=2)]}
        report = self.run_wf(wf)
        # the visited (tool, args) set caps retries: never more than max_attempts
        self.assertGreaterEqual(len(report["steps"][0]["attempts"]), 1)
        self.assertLessEqual(len(report["steps"][0]["attempts"]), 2)
        self.assertEqual(report["steps"][0]["status"], "failed")

    def test_checkpoint_and_resume(self):
        self.add_tool("t1", "echo done-one")
        self.add_tool("t2", "echo done-two")
        wf = {"name": "ckpt", "steps": [
            self.step("a", tool="cli:t1"),
            self.step("b", tool="cli:t2", depends_on=["a"]),
        ]}
        report = self.run_wf(wf, run_id="fixedrun1")
        self.assertEqual(report["status"], "success")
        ckpt = os.path.join(self.state, "checkpoints", "fixedrun1.json")
        self.assertTrue(os.path.isfile(ckpt))
        # rerun with resume: completed steps come from the checkpoint
        report2 = self.run_wf(wf, run_id="fixedrun1", resume=True)
        self.assertEqual(report2["status"], "success")
        self.assertEqual({s["id"]: s["status"] for s in report2["steps"]}, {"a": "success", "b": "success"})

    def test_structured_logs_written(self):
        self.add_tool("t1", "echo hi")
        wf = {"name": "logs", "steps": [self.step("a", tool="cli:t1")]}
        report = self.run_wf(wf, run_id="logrun")
        log_path = os.path.join(self.state, "logs", "logrun.jsonl")
        self.assertTrue(os.path.isfile(log_path))
        events = [json.loads(l)["event"] for l in open(log_path)]
        self.assertIn("run_started", events)
        self.assertIn("step_started", events)
        self.assertIn("step_finished", events)
        self.assertIn("run_finished", events)

    def test_skill_step_deferred_not_faked(self):
        registry.upsert_capability(self.reg, {
            "id": "skill:web-reliability", "kind": "skill", "name": "web-reliability",
            "description": "web checks", "keywords": ["web"], "categories": ["web"],
            "path": "/skills/web-reliability", "permissions": ["fs.read"], "cost": {"tokens": 100},
        })
        wf = {"name": "defer", "steps": [self.step("a", tool="skill:web-reliability")]}
        report = self.run_wf(wf)
        self.assertEqual(report["steps"][0]["status"], "deferred")
        self.assertIn("instruction", report["steps"][0])

    def test_invalid_workflow_rejected(self):
        with self.assertRaises(ExecutionError):
            self.run_wf({"name": "bad", "steps": [{"id": "a", "command": ["echo"], "depends_on": ["ghost"]}]})

    def test_metrics_recorded(self):
        self.add_tool("t1", "echo ok")
        wf = {"name": "m", "steps": [self.step("a", tool="cli:t1")]}
        self.run_wf(wf)
        self.assertEqual(self.metrics.calls("cli:t1"), 1)
        self.assertGreater(self.metrics.reliability("cli:t1"), 0.5)
        self.assertEqual(len(self.metrics.history()), 1)

    def test_dry_run_executes_nothing(self):
        self.add_tool("t1", "echo real-output")
        wf = {"name": "dry", "steps": [self.step("a", tool="cli:t1")]}
        report = self.run_wf(wf, dry_run=True)
        self.assertEqual(report["steps"][0]["status"], "dry-run")
        self.assertEqual(self.metrics.calls("cli:t1"), 0)

    def test_approval_required_for_subcommand(self):
        self.add_tool("git", "echo pushed")
        self.policy = Policy({"approval_required": ["cli:git push"]})
        wf_push = {"name": "appr-sub", "steps": [self.step("a", tool="cli:git", args=["push"])]}
        report = self.run_wf(wf_push, approved=False)
        self.assertEqual(report["steps"][0]["status"], "approval-required")
        report2 = self.run_wf(wf_push, approved=True)
        self.assertEqual(report2["steps"][0]["status"], "success")
        wf_status = {"name": "appr-sub2", "steps": [self.step("a", tool="cli:git", args=["status"])]}
        report3 = self.run_wf(wf_status, approved=False)
        self.assertEqual(report3["steps"][0]["status"], "success")
