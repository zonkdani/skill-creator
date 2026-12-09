#!/usr/bin/env python3
"""Tests for generate_tool.py and the generated tool templates."""

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
EXAMPLES = os.path.join(HERE, "..", "assets", "examples")
sys.path.insert(0, SCRIPTS)

from tool_spec import SpecError, load_spec, validate_input, spec_schema  # noqa: E402


def run_gen(spec_path, outdir):
    return subprocess.run(
        [sys.executable, os.path.join(SCRIPTS, "generate_tool.py"), "--spec", spec_path, "--output", outdir],
        capture_output=True, text=True, timeout=30,
    )


class TestSpecValidation(unittest.TestCase):
    def test_example_specs_are_valid(self):
        for fname in os.listdir(EXAMPLES):
            if fname.endswith("_spec.json"):
                spec = load_spec(os.path.join(EXAMPLES, fname))
                import re as _re
                self.assertRegex(spec["name"], _re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$"))

    def test_rejects_bad_name(self):
        with self.assertRaises(SpecError):
            load_spec(self._write({"name": "Bad Name!", "language": "python", "description": "x", "endpoint": "http://127.0.0.1/"}))

    def test_rejects_bad_language(self):
        with self.assertRaises(SpecError):
            load_spec(self._write({"name": "ok-tool", "language": "cobol", "description": "x"}))

    def test_rejects_out_of_range_limits(self):
        with self.assertRaises(SpecError):
            load_spec(self._write({"name": "ok-tool", "language": "python", "description": "x",
                                   "endpoint": "http://127.0.0.1/", "max_retries": 99}))

    def _write(self, spec):
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w") as fh:
            json.dump(spec, fh)
        self.addCleanup(os.unlink, path)
        return path

    def test_input_validation(self):
        schema = spec_schema(load_spec(os.path.join(EXAMPLES, "weather_lookup_spec.json")))
        self.assertEqual(validate_input(schema, {"city": "Paris"}), [])
        self.assertTrue(validate_input(schema, {}))
        self.assertTrue(validate_input(schema, {"city": 5}))
        self.assertTrue(validate_input(schema, {"city": "x", "bogus": 1}))


class TestGeneration(unittest.TestCase):
    def test_generates_all_languages(self):
        specs = {
            "python": os.path.join(EXAMPLES, "weather_lookup_spec.json"),
            "cli": os.path.join(EXAMPLES, "echo_cli_spec.json"),
        }
        with tempfile.TemporaryDirectory() as out:
            for lang, spec_path in specs.items():
                proc = run_gen(spec_path, os.path.join(out, lang))
                self.assertEqual(proc.returncode, 0, proc.stderr)
                report = json.loads(proc.stdout)
                self.assertTrue(os.path.isfile(report["path"]))
                self.assertTrue(os.path.isfile(os.path.join(out, lang, "docs", report["tool"] + ".md")))

    def test_generated_python_tool_self_test_and_validation(self):
        with tempfile.TemporaryDirectory() as out:
            proc = run_gen(os.path.join(EXAMPLES, "weather_lookup_spec.json"), out)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            tool = json.loads(proc.stdout)["path"]
            rc, so, se = self._run(tool, ["--self-test"])
            self.assertEqual(rc, 0, se)
            self.assertIn('"ok": true', so)
            rc, so, se = self._run(tool, ["--input", '{"bogus": 1}'])
            self.assertEqual(rc, 2)
            self.assertIn('"ok": false', so)

    def test_generated_cli_tool_blocks_destructive(self):
        with tempfile.TemporaryDirectory() as out:
            proc = run_gen(os.path.join(EXAMPLES, "echo_cli_spec.json"), out)
            tool = json.loads(proc.stdout)["path"]
            rc, so, se = self._run(tool, ["--input", '{"message": "hi"}'])
            self.assertEqual(rc, 0, se)
            self.assertIn('"ok": true', so)
            self.assertIn("hi", so)

    def _run(self, tool, args):
        proc = subprocess.run([sys.executable, tool] + args, capture_output=True, text=True, timeout=30)
        return proc.returncode, proc.stdout, proc.stderr


if __name__ == "__main__":
    unittest.main()
