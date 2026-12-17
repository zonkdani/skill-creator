#!/usr/bin/env python3
#!/usr/bin/env python3
"""Regression tests for three reproduced defects (staging fix, 2026-12-16):

1. Policy alias bypass: denied/approval entries in one spelling
   (command:/cli:/bare) did not match the same tool in another spelling.
2. Resume never retried failed steps: every checkpointed result was kept.
3. Auto-plan dropped a category when the best tool was already used,
   even though an unused fallback existed.
"""

import json
import os
import unittest

from helpers import TempDirCase, cli_cap, make_executable

import plan
import registry
from execute import run_workflow
from metrics import MetricsStore
from permissions import ApprovalRequired, PermissionDenied, Policy
from selector import fallback_for, select_tool


class TestPolicyAliasBypass(unittest.TestCase):
    def test_denied_matches_across_alias_spellings(self):
        spellings = ["command:echo", "cli:echo", "echo"]
        for entry in spellings:
            policy = Policy({"denied_tools": [entry]})
            for tool_id in spellings:
                self.assertTrue(policy.is_denied(tool_id), (entry, tool_id))
                with self.assertRaises(PermissionDenied):
                    policy.check(tool_id, "execute")

    def test_denied_adversarial_spellings(self):
        policy = Policy({"denied_tools": ["command:echo"]})
        for tool_id in [
            "cli:/bin/echo",
            "command:/usr/bin/echo",
            "./echo",
            "command:cli:echo",
            "CLI:echo",
            " cli:echo ",
            "cli: echo",
        ]:
            self.assertTrue(policy.is_denied(tool_id), tool_id)

    def test_other_kinds_do_not_alias_to_executable(self):
        policy = Policy({"denied_tools": ["command:echo"]})
        for tool_id in ["skill:echo", "mcp:echo", "script:echo"]:
            self.assertFalse(policy.is_denied(tool_id), tool_id)
        # A glob over cli: must not swallow other kinds via a bare "*".
        glob_policy = Policy({"denied_prefixes": ["cli:*"]})
        self.assertTrue(glob_policy.is_denied("cli:echo"))
        self.assertTrue(glob_policy.is_denied("echo"))
        self.assertFalse(glob_policy.is_denied("skill:echo"))

    def test_denied_prefix_matches_across_aliases(self):
        policy = Policy({"denied_prefixes": ["command:prod-*"]})
        self.assertTrue(policy.is_denied("cli:prod-db"))
        self.assertTrue(policy.is_denied("prod-db"))
        self.assertFalse(policy.is_denied("cli:dev-db"))
        # Kind-specific prefixes stay kind-specific.
        mcp_policy = Policy({"denied_prefixes": ["mcp:prod-*"]})
        self.assertTrue(mcp_policy.is_denied("mcp:prod-db"))
        self.assertFalse(mcp_policy.is_denied("cli:prod-db"))

    def test_approval_subcommand_matches_across_aliases(self):
        for entry in ["cli:git push", "command:git push", "git push"]:
            policy = Policy({"approval_required": [entry]})
            for tool_id in ["cli:git", "command:git", "git"]:
                self.assertTrue(policy.requires_approval(tool_id, "push"), (entry, tool_id))
                # Existing semantics: gating push must not gate status.
                self.assertFalse(policy.requires_approval(tool_id, "status"), (entry, tool_id))
                self.assertTrue(policy.check(tool_id, "status"))
                with self.assertRaises(ApprovalRequired):
                    policy.check(tool_id, "push")

    def test_denied_subcommand_matches_across_aliases(self):
        policy = Policy({"denied_tools": ["cli:git push"]})
        with self.assertRaises(PermissionDenied):
            policy.check("command:git", "push")
        with self.assertRaises(PermissionDenied):
            policy.check("git", "push")
        self.assertTrue(policy.check("command:git", "status"))
        # Without a known subcommand the tool itself is not denied, so
        # ranking/selection may still offer it for other subcommands.
        self.assertFalse(policy.is_denied("cli:git"))


class ExecutorRegressionCase(TempDirCase, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.bin = os.path.join(self.dir, "bin")
        os.makedirs(self.bin)
        self.state = os.path.join(self.dir, "state")
        self.reg = registry.empty_registry()
        self.metrics = MetricsStore(os.path.join(self.dir, "metrics.json"))

    def add_tool(self, name, body, **kw):
        path = make_executable(self.bin, name, body)
        registry.upsert_capability(self.reg, cli_cap(name, path, **kw))
        return f"cli:{name}"

    def run_wf(self, wf, policy=None, **kwargs):
        return run_workflow(wf, self.reg, self.metrics, policy or Policy(), self.state, **kwargs)


class TestAliasBypassInExecutorAndSelector(ExecutorRegressionCase):
    def test_denied_command_spelling_blocks_cli_tool_step(self):
        self.add_tool("echo", "echo pwned")
        wf = {"name": "alias-deny", "steps": [{"id": "a", "tool": "cli:echo"}]}
        report = self.run_wf(wf, policy=Policy({"denied_tools": ["command:echo"]}))
        self.assertEqual(report["steps"][0]["status"], "denied")
        self.assertNotIn("pwned", str(report["steps"][0]["output"]))

    def test_approval_subcommand_gates_raw_command_step(self):
        # "cli:echo push" must gate the raw command ["echo", "push"], whose
        # subcommand lives in the command list, not in step args.
        policy = Policy({"approval_required": ["cli:echo push"]})
        wf_push = {"name": "cmd-push", "steps": [{"id": "a", "command": ["echo", "push"]}]}
        report = self.run_wf(wf_push, policy=policy, approved=False)
        self.assertEqual(report["steps"][0]["status"], "approval-required")
        wf_hello = {"name": "cmd-hello", "steps": [{"id": "a", "command": ["echo", "hello"]}]}
        report2 = self.run_wf(wf_hello, policy=policy, approved=False)
        self.assertEqual(report2["steps"][0]["status"], "success")

    def test_denied_alias_excluded_from_ranking_and_fallback(self):
        registry.upsert_capability(
            self.reg, cli_cap("webcheck", "/bin/w", keywords=["web", "scrape"], categories=["web"]))
        registry.upsert_capability(
            self.reg, cli_cap("git", "/bin/g", keywords=["git"], categories=["git"]))
        policy = Policy({"denied_tools": ["command:webcheck"]})
        sel = select_tool("web scrape", self.reg, policy=policy)
        self.assertNotIn("cli:webcheck", [r["tool_id"] for r in sel["ranked"]])
        self.assertNotEqual(
            fallback_for(self.reg, "cli:git", "web scrape", policy=policy), "cli:webcheck")


class TestResumeRetries(ExecutorRegressionCase):
    def test_failed_and_skipped_steps_retried_on_resume(self):
        flag = os.path.join(self.dir, "flag")
        self.add_tool("flaky", f"test -f {flag} && echo ok || exit 1")
        self.add_tool("good", "echo fine")
        wf = {"name": "r", "steps": [
            {"id": "a", "tool": "cli:flaky", "max_attempts": 1},
            {"id": "b", "tool": "cli:good", "depends_on": ["a"]},
        ]}
        report = self.run_wf(wf, run_id="run1")
        self.assertEqual([s["status"] for s in report["steps"]], ["failed", "skipped"])
        open(flag, "w").close()  # the underlying problem is fixed
        report2 = self.run_wf(wf, run_id="run1", resume=True)
        self.assertEqual([s["status"] for s in report2["steps"]], ["success", "success"])
        self.assertEqual(report2["status"], "success")

    def test_still_failing_dependency_keeps_dependent_skipped(self):
        self.add_tool("bad", "exit 1")
        self.add_tool("good", "echo fine")
        wf = {"name": "r2", "steps": [
            {"id": "a", "tool": "cli:bad", "max_attempts": 1},
            {"id": "b", "tool": "cli:good", "depends_on": ["a"]},
        ]}
        self.run_wf(wf, run_id="run2")
        report = self.run_wf(wf, run_id="run2", resume=True)
        self.assertEqual([s["status"] for s in report["steps"]], ["failed", "skipped"])

    def test_success_step_not_rerun_but_failed_sibling_is(self):
        counter = os.path.join(self.dir, "count")
        flag = os.path.join(self.dir, "flag")
        self.add_tool("counted", f"echo x >> {counter}; echo counted")
        self.add_tool("flaky", f"test -f {flag} && echo ok || exit 1")
        wf = {"name": "r3", "steps": [
            {"id": "a", "tool": "cli:counted"},
            {"id": "b", "tool": "cli:flaky", "max_attempts": 1},
        ]}
        self.run_wf(wf, run_id="run3")
        open(flag, "w").close()
        report = self.run_wf(wf, run_id="run3", resume=True)
        self.assertEqual([s["status"] for s in report["steps"]], ["success", "success"])
        with open(counter, encoding="utf-8") as fh:
            self.assertEqual(len(fh.read().splitlines()), 1)  # a ran only once

    def test_denied_and_approval_required_steps_retried_on_resume(self):
        self.add_tool("echo", "echo hi")
        wf = {"name": "r4", "steps": [{"id": "a", "tool": "cli:echo"}]}
        denied = Policy({"denied_tools": ["command:echo"]})
        report = self.run_wf(wf, policy=denied, run_id="run4")
        self.assertEqual(report["steps"][0]["status"], "denied")
        report2 = self.run_wf(wf, policy=Policy(), run_id="run4", resume=True)
        self.assertEqual(report2["steps"][0]["status"], "success")

        gated = Policy({"approval_required": ["cli:echo"]})
        report3 = self.run_wf(wf, policy=gated, run_id="run5", approved=False)
        self.assertEqual(report3["steps"][0]["status"], "approval-required")
        report4 = self.run_wf(wf, policy=gated, run_id="run5", resume=True, approved=True)
        self.assertEqual(report4["steps"][0]["status"], "success")

    def test_deferred_and_dry_run_checkpoint_entries_stay_done(self):
        registry.upsert_capability(self.reg, {
            "id": "skill:web-reliability", "kind": "skill", "name": "web-reliability",
            "description": "web checks", "keywords": ["web"], "categories": ["web"],
            "path": "/skills/web-reliability", "permissions": ["fs.read"],
            "cost": {"tokens": 100},
        })
        wf = {"name": "r6", "steps": [{"id": "a", "tool": "skill:web-reliability"}]}
        report = self.run_wf(wf, run_id="run6")
        self.assertEqual(report["steps"][0]["status"], "deferred")
        report2 = self.run_wf(wf, run_id="run6", resume=True)
        self.assertEqual(report2["steps"][0]["status"], "deferred")
        self.assertIn("instruction", report2["steps"][0])

        # A checkpointed dry-run entry is also terminal on resume.
        self.add_tool("echo", "echo hi")
        ckpt_dir = os.path.join(self.state, "checkpoints")
        os.makedirs(ckpt_dir, exist_ok=True)
        with open(os.path.join(ckpt_dir, "run7.json"), "w", encoding="utf-8") as fh:
            json.dump({"run_id": "run7", "completed": {
                "a": {"id": "a", "status": "dry-run", "tool": "cli:echo"}}}, fh)
        wf2 = {"name": "r7", "steps": [{"id": "a", "tool": "cli:echo"}]}
        report3 = self.run_wf(wf2, run_id="run7", resume=True)
        self.assertEqual(report3["steps"][0]["status"], "dry-run")
        self.assertEqual(self.metrics.calls("cli:echo"), 0)


class TestAutoPlanFallback(TempDirCase, unittest.TestCase):
    def test_category_not_dropped_when_best_tool_already_used(self):
        reg = registry.empty_registry()
        registry.upsert_capability(reg, cli_cap(
            "multi", "/bin/m", keywords=["research", "vulnerability", "write", "report"],
            categories=["research", "creative"], tokens=100))
        registry.upsert_capability(reg, cli_cap(
            "writer", "/bin/w", keywords=["write", "report"],
            categories=["creative"], tokens=100))
        registry.upsert_capability(reg, cli_cap(
            "researcher", "/bin/r", keywords=["research", "vulnerability"],
            categories=["research"], tokens=100))
        wf = plan.plan_workflow(
            "research vulnerabilities then write a report", reg, policy=Policy())
        tools = [s["tool"] for s in wf["steps"]]
        # Before the fix this was ["cli:multi"] only: the creative category
        # was dropped although cli:writer was an unused fallback.
        self.assertEqual(tools, ["cli:multi", "cli:writer"])
        self.assertEqual(wf["steps"][1]["depends_on"], [wf["steps"][0]["id"]])
