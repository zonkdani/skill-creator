#!/usr/bin/env python3
"""Unit tests for the captcha-handler skill scripts (stdlib only)."""

import json
import os
import subprocess
import sys
import tempfile
import unittest

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(SKILL_ROOT, "scripts")
FIXTURES = os.path.join(SKILL_ROOT, "assets", "fixtures")

sys.path.insert(0, SCRIPTS)
import detect_captcha  # noqa: E402
import diagnose  # noqa: E402


def run_script(name, *args, stdin=None):
    cmd = [sys.executable, os.path.join(SCRIPTS, name)] + list(args)
    return subprocess.run(cmd, capture_output=True, text=True, input=stdin)


class TestDetectCaptcha(unittest.TestCase):
    def detect_file(self, name):
        proc = run_script("detect_captcha.py", os.path.join(FIXTURES, name))
        self.assertEqual(proc.returncode in (0, 1), True, proc.stderr)
        return proc.returncode, json.loads(proc.stdout)

    def test_recaptcha_detected(self):
        code, report = self.detect_file("recaptcha.html")
        self.assertEqual(code, 1)
        self.assertTrue(report["detected"])
        providers = [c["provider"] for c in report["challenges"]]
        self.assertIn("recaptcha", providers)
        self.assertTrue(report["human_verification_required"])
        self.assertEqual(report["recommended_action"], "pause-task-and-request-human-verification")

    def test_hcaptcha_detected(self):
        code, report = self.detect_file("hcaptcha.html")
        self.assertEqual(code, 1)
        providers = [c["provider"] for c in report["challenges"]]
        self.assertIn("hcaptcha", providers)

    def test_turnstile_detected(self):
        code, report = self.detect_file("turnstile.html")
        self.assertEqual(code, 1)
        providers = [c["provider"] for c in report["challenges"]]
        self.assertIn("turnstile", providers)

    def test_cloudflare_challenge_detected(self):
        code, report = self.detect_file("cloudflare-challenge.html")
        self.assertEqual(code, 1)
        providers = [c["provider"] for c in report["challenges"]]
        self.assertIn("cloudflare-challenge", providers)

    def test_clean_page_not_detected(self):
        code, report = self.detect_file("clean.html")
        self.assertEqual(code, 0)
        self.assertFalse(report["detected"])
        self.assertEqual(report["recommended_action"], "continue-task")

    def test_stdin_input(self):
        proc = run_script("detect_captcha.py", "-", stdin='<div class="g-recaptcha" data-sitekey="x"></div>')
        report = json.loads(proc.stdout)
        self.assertTrue(report["detected"])

    def test_missing_file_errors(self):
        proc = run_script("detect_captcha.py", "/nonexistent/page.html")
        self.assertEqual(proc.returncode, 2)

    def test_detect_function_directly(self):
        report = detect_captcha.detect("<html>verify you are human</html>")
        self.assertTrue(report["detected"])
        self.assertEqual(report["recommended_action"], "inspect-page-manually-possible-unlabeled-challenge")


class TestCaptchaState(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = os.path.join(self.tmp.name, "state.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_full_happy_flow(self):
        run_script("captcha_state.py", "--state", self.state, "start",
                   "--task", "Fill the signup form", "--session-ref", "/home/user/browser-profile")
        proc = run_script("captcha_state.py", "--state", self.state, "await-human",
                          "--provider", "recaptcha", "--url", "https://example.com/signup",
                          "--note", "Captcha appeared on submit")
        self.assertEqual(proc.returncode, 0)
        proc = run_script("captcha_state.py", "--state", self.state, "verified", "--provider", "recaptcha")
        self.assertEqual(proc.returncode, 0)
        proc = run_script("captcha_state.py", "--state", self.state, "resume")
        self.assertEqual(proc.returncode, 0)
        out = json.loads(proc.stdout)
        self.assertTrue(out["resumable"])
        self.assertEqual(out["task"], "Fill the signup form")
        self.assertEqual(out["session_ref"], "/home/user/browser-profile")
        self.assertEqual(out["provider"], "recaptcha")

    def test_resume_blocked_while_awaiting_human(self):
        run_script("captcha_state.py", "--state", self.state, "start", "--task", "t")
        run_script("captcha_state.py", "--state", self.state, "await-human",
                   "--provider", "turnstile", "--url", "https://example.com")
        proc = run_script("captcha_state.py", "--state", self.state, "resume")
        self.assertEqual(proc.returncode, 2)
        self.assertFalse(json.loads(proc.stdout)["resumable"])

    def test_error_marks_blocked_for_site_blocked(self):
        run_script("captcha_state.py", "--state", self.state, "start", "--task", "t")
        run_script("captcha_state.py", "--state", self.state, "error",
                   "--code", "site-blocked", "--message", "403 from site")
        proc = run_script("captcha_state.py", "--state", self.state, "status")
        state = json.loads(proc.stdout)
        self.assertEqual(state["status"], "blocked")
        self.assertEqual(state["error"]["code"], "site-blocked")

    def test_history_is_timestamped(self):
        run_script("captcha_state.py", "--state", self.state, "start", "--task", "t")
        run_script("captcha_state.py", "--state", self.state, "await-human",
                   "--provider", "hcaptcha", "--url", "https://example.com")
        proc = run_script("captcha_state.py", "--state", self.state, "status")
        state = json.loads(proc.stdout)
        events = [h["event"] for h in state["history"]]
        self.assertEqual(events, ["start", "await-human"])
        self.assertTrue(all("time" in h for h in state["history"]))


class TestDiagnose(unittest.TestCase):
    def test_site_blocked_tells_agent_to_stop(self):
        report = diagnose.diagnose("site-blocked", "403 Forbidden")
        self.assertTrue(report["stop_and_report_to_user"])
        self.assertIn("403", report["likely_causes"][0])

    def test_timeout_is_retryable(self):
        report = diagnose.diagnose("timeout")
        self.assertFalse(report["stop_and_report_to_user"])

    def test_unknown_code_defaults_to_cautious(self):
        report = diagnose.diagnose("something-new")
        self.assertTrue(report["stop_and_report_to_user"])

    def test_cli_reads_state_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_path = os.path.join(tmp, "s.json")
            run_script("captcha_state.py", "--state", state_path, "start", "--task", "t")
            run_script("captcha_state.py", "--state", state_path, "error",
                       "--code", "challenge-loop", "--message", "loop")
            proc = run_script("diagnose.py", "--state", state_path)
            self.assertEqual(proc.returncode, 0)
            report = json.loads(proc.stdout)
            self.assertEqual(report["code"], "challenge-loop")


if __name__ == "__main__":
    unittest.main()
