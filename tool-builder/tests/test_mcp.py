#!/usr/bin/env python3
"""Tests for make_mcp.py: server scaffolding from specs and from OpenAPI."""

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
EXAMPLES = os.path.join(HERE, "..", "assets", "examples")
FIXTURES = os.path.join(HERE, "fixtures")


def rpc(server_path, messages):
    proc = subprocess.run(
        [sys.executable, server_path],
        input="\n".join(json.dumps(m) for m in messages) + "\n",
        capture_output=True, text=True, timeout=30,
    )
    return proc, [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]


class TestMakeMcp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tools_dir = os.path.join(self.tmp.name, "tools")
        gen = subprocess.run(
            [sys.executable, os.path.join(SCRIPTS, "generate_tool.py"),
             "--spec", os.path.join(EXAMPLES, "weather_lookup_spec.json"),
             "--output", self.tools_dir],
            capture_output=True, text=True, timeout=30)
        self.assertEqual(gen.returncode, 0, gen.stderr)
        self.tool = json.loads(gen.stdout)["path"]

    def tearDown(self):
        self.tmp.cleanup()

    def _make_server(self, *extra):
        out = os.path.join(self.tmp.name, "server.py")
        proc = subprocess.run(
            [sys.executable, os.path.join(SCRIPTS, "make_mcp.py"), "--output", out,
             "--spec", os.path.join(EXAMPLES, "weather_lookup_spec.json"),
             "--tools-dir", self.tools_dir, "--name", "test-server"] + list(extra),
            capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return out, json.loads(proc.stdout)

    def test_server_from_spec(self):
        server, report = self._make_server()
        self.assertIn("weather-lookup", report["tools"])
        proc, responses = rpc(server, [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "weather-lookup", "arguments": {"bogus": 1}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
             "params": {"name": "nope", "arguments": {}}},
        ])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(responses[0]["result"]["serverInfo"]["name"], "test-server")
        tools = responses[1]["result"]["tools"]
        self.assertEqual(tools[0]["name"], "weather-lookup")
        self.assertIn("city", tools[0]["inputSchema"]["properties"])
        self.assertTrue(responses[2]["result"]["isError"])
        self.assertIn("unexpected field", responses[2]["result"]["content"][0]["text"])
        self.assertEqual(responses[3]["error"]["code"], -32602)

    def test_server_from_openapi(self):
        out = os.path.join(self.tmp.name, "openapi_server.py")
        proc = subprocess.run(
            [sys.executable, os.path.join(SCRIPTS, "make_mcp.py"),
             "--from-openapi", os.path.join(FIXTURES, "sample_openapi.json"),
             "--output", out, "--name", "city-api"],
            capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertIn("lookup-city", report["tools"])
        self.assertIn("echo-payload", report["tools"])
        proc2, responses = rpc(out, [{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}])
        names = [t["name"] for t in responses[0]["result"]["tools"]]
        self.assertEqual(names, ["lookup-city", "echo-payload"])

    def test_openapi_conversion_rejects_garbage(self):
        bad = os.path.join(self.tmp.name, "bad.json")
        with open(bad, "w") as fh:
            json.dump({"hello": "world"}, fh)
        proc = subprocess.run(
            [sys.executable, os.path.join(SCRIPTS, "make_mcp.py"),
             "--from-openapi", bad, "--output", os.path.join(self.tmp.name, "x.py")],
            capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()
