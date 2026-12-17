#!/usr/bin/env python3
"""Regression tests: subcommand gate hardening + executor safety fixes."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from helpers import cli_cap, make_executable  # noqa: E402
from execute import ExecutionError, run_workflow  # noqa: E402
from permissions import Policy, command_gate_targets, extract_subcommand  # noqa: E402


def run_step(step, policy, reg=None):
    reg = reg or {"capabilities": []}
    with tempfile.TemporaryDirectory() as td:
        wf = {"name": "t", "steps": [step]}
        return run_workflow(wf, reg, None, policy, td)["steps"][0]


class TestGateExtraction(unittest.TestCase):
    def test_flags_before_subcommand(self):
        self.assertEqual(extract_subcommand(["-C", "/repo", "push"]), "push")
        self.assertEqual(extract_subcommand(["--git-dir=/x", "push"]), "push")
        self.assertEqual(extract_subcommand(["-c", "user.name=x", "push"]), "push")
        self.assertEqual(extract_subcommand(["-C/repo", "status"]), "status")
        self.assertEqual(extract_subcommand(["commit", "-m", "push"]), "commit")
        self.assertEqual(extract_subcommand([]), "execute")

    def test_wrappers_unwrapped(self):
        for argv in (["env", "FOO=1", "git", "push"], ["sudo", "-u", "root", "git", "push"],
                     ["/usr/bin/git", "-C", "/r", "push"], ["timeout", "5", "git", "push"],
                     ["env", "-i", "PATH=/bin", "git", "push"]):
            self.assertIn(("git", "push"), command_gate_targets(argv), argv)

    def test_shell_script_segments(self):
        targets = command_gate_targets(["sh", "-c", "cd /tmp && git push; echo done"])
        self.assertIn(("git", "push"), targets)
        self.assertIn(("sh", "execute"), targets)


class TestGateEnforcement(unittest.TestCase):
    def setUp(self):
        self.policy = Policy({"approval_required": ["cli:git push"],
                              "denied_tools": ["command:rm"]})

    def test_raw_command_flag_bypass_blocked(self):
        for cmd in (["git", "-C", "/repo", "push"], ["env", "FOO=1", "git", "push"],
                    ["sudo", "git", "push"], ["/usr/bin/git", "--git-dir=/x", "push"],
                    ["sh", "-c", "git push"], ["git", "-c", "a=b", "push"]):
            res = run_step({"id": "s", "command": cmd}, self.policy)
            self.assertEqual(res["status"], "approval-required", cmd)

    def test_status_not_gated(self):
        res = run_step({"id": "s", "command": ["git", "-C", "/repo", "status"]},
                       self.policy)
        self.assertNotEqual(res["status"], "approval-required")

    def test_denied_through_wrapper(self):
        res = run_step({"id": "s", "command": ["sudo", "rm", "-rf", "/tmp/x"]}, self.policy)
        self.assertEqual(res["status"], "denied")
        res = run_step({"id": "s", "command": ["env", "X=1", "/bin/rm", "f"]}, self.policy)
        self.assertEqual(res["status"], "denied")

    def test_cli_tool_args_flag_bypass_blocked(self):
        with tempfile.TemporaryDirectory() as td:
            script = make_executable(td, "git", "echo ran")
            reg = {"capabilities": [cli_cap("git", script)]}
            res = run_step({"id": "s", "tool": "cli:git", "args": ["-C", "/repo", "push"]},
                           self.policy, reg)
            self.assertEqual(res["status"], "approval-required")
            res = run_step({"id": "s", "tool": "cli:git", "args": ["status"]},
                           self.policy, reg)
            self.assertEqual(res["status"], "success")


class TestExecutorSafety(unittest.TestCase):
    def test_run_id_traversal_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            wf = {"name": "t", "steps": [{"id": "s", "command": ["echo", "hi"]}]}
            with self.assertRaises(ExecutionError):
                run_workflow(wf, {"capabilities": []}, None, Policy(), td, run_id="../evil")

    def test_stderr_false_success_detected(self):
        res = run_step({"id": "s", "command": ["python3", "-c",
                        "import sys; print('ERROR: boom', file=sys.stderr)"]}, Policy())
        self.assertEqual(res["status"], "failed")

    def test_secret_redacted_from_output(self):
        res = run_step({"id": "s", "command": ["python3", "-c",
                        "print('api_key: hunter2secretvalue'); print('sk-1234567890abcdefghij')"]},
                       Policy())
        self.assertNotIn("hunter2secretvalue", res["output"] or "")
        self.assertNotIn("sk-1234567890abcdefghij", res["output"] or "")
        self.assertIn("[REDACTED]", res["output"] or "")


if __name__ == "__main__":
    unittest.main()
