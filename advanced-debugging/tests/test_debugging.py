#!/usr/bin/env python3
"""Offline tests for the advanced-debugging skill."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

import trace_parser  # noqa: E402
import error_classifier as ec  # noqa: E402
import root_cause as rc  # noqa: E402
import failure_history as fh  # noqa: E402

PY_TRACEBACK = """Traceback (most recent call last):
  File "/repo/shop/cart.py", line 8, in checkout
    return pricing.calculate_total(prices, discount_percent)
  File "/repo/shop/pricing.py", line 4, in calculate_total
    return subtotal - discount_percent
AssertionError: 90 != 100
"""

JS_STACK = """Error: Request failed with status code 403
    at Client.request (/repo/src/client.js:42:10)
    at processTicksAndRejections (node:internal/process/task_queues:95:5)
"""

JSON_ERR = 'json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)'

TIMEOUT_MSG = "requests.exceptions.ReadTimeout: HTTPSConnectionPool(host='api.example.com'): Read timed out. (read timeout=10)"

RATE_MSG = "HTTP 429 Too Many Requests: rate limit exceeded"

SERVER_MSG = "HTTP 500 Internal Server Error"

GATEWAY_MSG = "HTTP 502 Bad Gateway from upstream"

DEP_MSG = "ModuleNotFoundError: No module named 'nonexistent_pkg'"

ASYNC_MSG = "RuntimeError: coroutine 'fetch' was never awaited"


class TestTraceParser(unittest.TestCase):
    def test_parse_python_frames(self):
        p = trace_parser.parse_python_traceback(PY_TRACEBACK, root="/repo")
        self.assertEqual(p["language"], "python")
        self.assertEqual(p["exception_type"], "AssertionError")
        self.assertIn("90 != 100", p["exception_message"])
        files = [f["file"] for f in p["frames"]]
        self.assertIn("/repo/shop/cart.py", files)
        self.assertIn("/repo/shop/pricing.py", files)

    def test_project_frame_flag(self):
        p = trace_parser.parse_python_traceback(PY_TRACEBACK, root="/repo")
        self.assertTrue(all(f["is_project"] for f in p["frames"]))
        p2 = trace_parser.parse_python_traceback(PY_TRACEBACK, root="/other")
        self.assertFalse(any(f["is_project"] for f in p2["frames"]))

    def test_parse_js_stack(self):
        p = trace_parser.parse_js_stack(JS_STACK, root="/repo")
        self.assertEqual(p["language"], "javascript")
        self.assertEqual(p["exception_type"], "Error")
        self.assertIn("403", p["exception_message"])
        self.assertTrue(p["frames"][0]["is_project"])
        self.assertEqual(p["frames"][0]["function"], "Client.request")

    def test_detect_language(self):
        self.assertEqual(trace_parser.detect_language(PY_TRACEBACK), "python")
        self.assertEqual(trace_parser.detect_language(JS_STACK), "javascript")
        self.assertEqual(trace_parser.detect_language("random text"), "unknown")

    def test_parse_unknown(self):
        p = trace_parser.parse_trace("just some text")
        self.assertEqual(p["language"], "unknown")
        self.assertEqual(p["exception_type"], "UnknownError")


class TestClassifier(unittest.TestCase):
    def _cls(self, exc, msg):
        return ec.classify_exception(exc, msg, frames=[])

    def test_http_403(self):
        c = self._cls("HTTPError", "403 Forbidden: access denied")
        self.assertEqual(c["category"], "http_403")

    def test_http_429(self):
        c = self._cls("HTTPError", RATE_MSG)
        self.assertEqual(c["category"], "http_429")

    def test_http_500(self):
        c = self._cls("HTTPError", SERVER_MSG)
        self.assertEqual(c["category"], "http_500")

    def test_http_502(self):
        c = self._cls("HTTPError", GATEWAY_MSG)
        self.assertEqual(c["category"], "http_502")

    def test_timeout(self):
        c = self._cls("ReadTimeout", TIMEOUT_MSG)
        self.assertEqual(c["category"], "timeout")

    def test_json_parse(self):
        c = self._cls("JSONDecodeError", JSON_ERR)
        self.assertEqual(c["category"], "json_parse")

    def test_dependency_conflict(self):
        c = self._cls("ModuleNotFoundError", DEP_MSG)
        self.assertEqual(c["category"], "dependency_conflict")

    def test_async_error(self):
        c = self._cls("RuntimeError", ASYNC_MSG)
        self.assertEqual(c["category"], "async_error")

    def test_logic_error(self):
        c = self._cls("AssertionError", "90 != 100")
        self.assertEqual(c["category"], "logic_error")

    def test_signature_stable_and_dedup(self):
        a = ec.make_signature("logic_error", "AssertionError", "90 != 100")
        b = ec.make_signature("logic_error", "AssertionError", "90 != 100")
        c = ec.make_signature("logic_error", "AssertionError", "91 != 100")
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)

    def test_dedup_signatures(self):
        cls = [self._cls("AssertionError", "90 != 100") for _ in range(3)]
        cls.append(self._cls("ReadTimeout", TIMEOUT_MSG))
        groups = ec.dedup_signatures(cls)
        self.assertEqual(len(groups), 2)
        top = max(groups.values(), key=lambda g: g["count"])
        self.assertEqual(top["count"], 3)


class TestRootCause(unittest.TestCase):
    def test_hypotheses_never_confirmed_by_default(self):
        parsed = trace_parser.parse_python_traceback(PY_TRACEBACK, root="/repo")
        cls = ec.classify_exception(parsed["exception_type"], parsed["exception_message"], parsed["frames"])
        hyps = rc.generate_hypotheses(parsed, cls, root="/repo")
        self.assertGreater(len(hyps), 0)
        self.assertTrue(all(h["confirmed"] is False for h in hyps))
        self.assertTrue(any(h["confidence"] in ("low", "medium", "high") for h in hyps))

    def test_confirm_requires_evidence(self):
        parsed = trace_parser.parse_python_traceback(PY_TRACEBACK, root="/repo")
        cls = ec.classify_exception(parsed["exception_type"], parsed["exception_message"])
        hyp = rc.generate_hypotheses(parsed, cls, root="/repo")[0]
        self.assertFalse(hyp["confirmed"])
        confirmed = rc.confirm_hypothesis(hyp, [])
        self.assertFalse(confirmed["confirmed"])
        confirmed = rc.confirm_hypothesis(hyp, ["tes reproduksi menunjukkan discount salah"])
        self.assertTrue(confirmed["confirmed"])

    def test_compare_failures(self):
        r = rc.compare_failures("abc", "abc")
        self.assertTrue(r["same_signature"])
        self.assertEqual(r["similarity"], 1.0)
        r2 = rc.compare_failures("abc", "def")
        self.assertFalse(r2["same_signature"])

    def test_repro_and_regression_plans(self):
        parsed = trace_parser.parse_python_traceback(PY_TRACEBACK, root="/repo")
        cls = ec.classify_exception(parsed["exception_type"], parsed["exception_message"])
        repro = rc.minimal_repro_plan(parsed, cls)
        reg = rc.regression_verification_plan(cls["signature"], related_tests=["tests/test_pricing.py"])
        self.assertGreater(len(repro), 3)
        self.assertTrue(any("test_pricing" in s for s in reg))

    def test_analyze_traceback_file(self):
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "tb.txt"
            f.write_text(PY_TRACEBACK, encoding="utf-8")
            result = rc.analyze_traceback_file(str(f), root="/repo")
            self.assertEqual(result["classification"]["category"], "logic_error")
            self.assertGreater(len(result["hypotheses"]), 0)


class TestFailureHistory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.hist = Path(self.tmp.name) / "history.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_record_and_load(self):
        fh.record_attempt(self.hist, "sig1", "logic_error", "failed", hypothesis="dugaan A")
        h = fh.load_history(self.hist)
        self.assertEqual(len(h["entries"]), 1)
        self.assertEqual(h["entries"][0]["outcome"], "failed")

    def test_detect_repeated_failures(self):
        for _ in range(3):
            fh.record_attempt(self.hist, "sigX", "timeout", "failed")
        fh.record_attempt(self.hist, "sigX", "timeout", "succeeded")
        fh.record_attempt(self.hist, "sigY", "http_429", "failed")
        fh.record_attempt(self.hist, "sigY", "http_429", "failed")
        rep = fh.detect_repeated_failures(fh.load_history(self.hist), threshold=2)
        sigs = {r["signature"] for r in rep}
        self.assertIn("sigY", sigs)
        self.assertNotIn("sigX", sigs)  # has a success

    def test_history_summary(self):
        fh.record_attempt(self.hist, "s1", "logic_error", "failed")
        fh.record_attempt(self.hist, "s1", "logic_error", "succeeded")
        s = fh.history_summary(fh.load_history(self.hist))
        self.assertEqual(s["total"], 2)
        self.assertEqual(s["by_outcome"]["failed"], 1)

    def test_redaction_removes_secrets(self):
        token = "ghp_" + "A" * 30
        text = f"auth failed with {token} and key=AIza" + "B" * 35
        out = fh.redact(text)
        self.assertNotIn(token, out)
        self.assertIn("[GITHUB_TOKEN]", out)
        self.assertIn("[GOOGLE_KEY]", out)

    def test_record_redacts_note(self):
        token = "ghp_" + "C" * 30
        entry = fh.record_attempt(self.hist, "s", "logic_error", "failed", note=f"used {token}")
        self.assertNotIn(token, entry["note"])
        self.assertIn("[GITHUB_TOKEN]", entry["note"])


class TestCLI(unittest.TestCase):
    def test_cli_parse_json(self):
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "tb.txt"
            f.write_text(PY_TRACEBACK, encoding="utf-8")
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = trace_parser.main(["parse", str(f), "--root", "/repo", "--json"])
            self.assertEqual(code, 0)
            data = json.loads(buf.getvalue())
            self.assertEqual(data["exception_type"], "AssertionError")

    def test_cli_classifier_json(self):
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "tb.txt"
            f.write_text(PY_TRACEBACK, encoding="utf-8")
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = ec.main([str(f), "--json"])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(buf.getvalue())["classification"]["category"], "logic_error")


UNITTEST_OUTPUT = """F
======================================================================
FAIL: test_add (test_calc.T.test_add)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/tmp/bugproj/test_calc.py", line 5, in test_add
    self.assertEqual(add(2, 3), 5)
AssertionError: -1 != 5

----------------------------------------------------------------------
Ran 1 test in 0.001s

FAILED (failures=1)
"""


class TestUnittestOutputAndRedactionRegressions(unittest.TestCase):
    """Regressions: AssertionError read as FAILED; secret redaction leaks."""

    def test_unittest_output_assertion_error(self):
        p = trace_parser.parse_trace(UNITTEST_OUTPUT)
        self.assertEqual(p["exception_type"], "AssertionError")
        self.assertIn("-1 != 5", p["exception_message"])
        c = ec.classify_exception(p["exception_type"], p["exception_message"], p["frames"])
        self.assertEqual(c["category"], "logic_error")

    def test_raw_traceback_still_assertion_error(self):
        p = trace_parser.parse_trace(PY_TRACEBACK)
        self.assertEqual(p["exception_type"], "AssertionError")

    def test_redaction_common_secret_formats(self):
        fake = "sk-FAKE0123456789abcdefFAKE"
        fake2 = "FAKE0123456789abcdefFAKE0123456789ab"
        formats = [
            f"api_key = '{fake}'",
            f"api_key={fake}",
            f"API_KEY: {fake}",
            f'{{"api_key": "{fake}"}}',
            f"Authorization: Bearer {fake}",
            f"key {fake} dipakai",
            f"MISTRAL_API_KEY={fake2}",
            f"api_key = '{fake2}'",
            "password=hunter2hunter2",
            "passphrase=hunter2hunter2",
            f'{{"password": "{fake2}"}}',
        ]
        for text in formats:
            out = fh.redact(text)
            self.assertNotIn(fake, out, text)
            self.assertNotIn(fake2, out, text)
            self.assertNotIn("hunter2hunter2", out, text)

    def test_redaction_leaves_ordinary_prose(self):
        text = "token expired; secret recipe; password reset failed"
        self.assertEqual(fh.redact(text), text)

    def test_record_redacts_every_field(self):
        fake = "sk-FAKE0123456789abcdefFAKE"
        with tempfile.TemporaryDirectory() as td:
            hist = Path(td) / "history.json"
            fh.record_attempt(
                hist, f"sig api_key={fake}", f"cat {fake}", "failed",
                hypothesis=f"mungkin api_key={fake} salah",
                note=f'config {{"api_key": "{fake}"}}')
            stored = hist.read_text(encoding="utf-8")
            self.assertNotIn(fake, stored)



class TestMissingInputFile(unittest.TestCase):
    """Regression: missing traceback file must not dump a raw traceback."""

    def test_missing_file_clean_error_nonzero(self):
        import contextlib
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as td:
            missing = str(Path(td) / "tidak-ada.txt")
            with contextlib.redirect_stderr(err):
                code = ec.main([missing])
        self.assertEqual(code, 2)
        out = err.getvalue()
        self.assertIn("error: cannot read traceback file", out)
        self.assertNotIn("Traceback", out)

    def test_directory_input_clean_error_nonzero(self):
        import contextlib
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as td:
            with contextlib.redirect_stderr(err):
                code = ec.main([td, "--json"])
        self.assertEqual(code, 2)
        self.assertNotIn("Traceback", err.getvalue())

if __name__ == "__main__":
    unittest.main()
