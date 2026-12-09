#!/usr/bin/env python3
"""Tests for tool-builder v2: multi-action, workflows, JSON-RPC, pagination,
batch, response parsing, dependencies, composition, regression, rollback.

All network goes to loopback fixtures only (mock_api + mock_rpc).
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
SCRIPTS = os.path.join(SKILL, "scripts")
FIXTURES = os.path.join(HERE, "fixtures")
EXAMPLES = os.path.join(SKILL, "assets", "examples")

sys.path.insert(0, SCRIPTS)
import audit_tool  # noqa: E402
import generate_tool  # noqa: E402
import registry as registry_mod  # noqa: E402
from tool_spec import SpecError, load_spec, validate_spec  # noqa: E402


def run(argv, timeout=60):
    proc = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    return proc.returncode, proc.stdout, proc.stderr


def load_fixture(name):
    path = os.path.join(FIXTURES, name)
    spec = importlib.util.spec_from_file_location(name.replace(".py", ""), path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def start_server(mod):
    server = mod.make_server(0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, server.server_address[1]


def spec_with_ports(path, api_port, rpc_port):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    text = text.replace("8765", str(api_port)).replace("8766", str(rpc_port))
    return json.loads(text)


def write_json(obj, path):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh)
    return path


def run_tool(tool, payload, timeout=30):
    rc, out, err = run([sys.executable, tool, "--input", json.dumps(payload)], timeout=timeout)
    try:
        return rc, json.loads(out)
    except json.JSONDecodeError:
        return rc, {"_raw": out, "_err": err}


class V2SpecValidationTests(unittest.TestCase):
    def test_v2_example_spec_valid(self):
        spec = load_spec(os.path.join(EXAMPLES, "multi_action_example_spec.json"))
        self.assertEqual(spec["version"], "2")
        self.assertEqual(len(spec["actions"]), 5)

    def test_v1_spec_still_valid(self):
        spec = load_spec(os.path.join(EXAMPLES, "weather_lookup_spec.json"))
        self.assertNotIn("version", spec)
        validate_spec(spec)

    def test_unpinned_dependency_rejected(self):
        spec = load_spec(os.path.join(EXAMPLES, "multi_action_example_spec.json"))
        spec["dependencies"] = [{"name": "requests", "version": ">=2.0"}]
        with self.assertRaises(SpecError):
            validate_spec(spec)

    def test_pinned_dependency_accepted(self):
        spec = load_spec(os.path.join(EXAMPLES, "multi_action_example_spec.json"))
        spec["dependencies"] = [{"name": "requests", "version": "==2.32.3"}]
        validate_spec(spec)

    def test_bad_pagination_rejected(self):
        spec = load_spec(os.path.join(EXAMPLES, "multi_action_example_spec.json"))
        spec["actions"][1]["pagination"]["max_pages"] = 0
        with self.assertRaises(SpecError):
            validate_spec(spec)

    def test_bad_workflow_condition_rejected(self):
        spec = load_spec(os.path.join(EXAMPLES, "multi_action_example_spec.json"))
        spec["workflows"][0]["steps"][1]["condition"] = {"field": "input.city"}
        with self.assertRaises(SpecError):
            validate_spec(spec)

    def test_unknown_workflow_action_rejected(self):
        spec = load_spec(os.path.join(EXAMPLES, "multi_action_example_spec.json"))
        spec["workflows"][0]["steps"][0]["action"] = "no-such-action"
        with self.assertRaises(SpecError):
            validate_spec(spec)

    def test_unknown_transform_rejected(self):
        spec = load_spec(os.path.join(EXAMPLES, "multi_action_example_spec.json"))
        spec["actions"][2]["transform"] = "no_such_function"
        with self.assertRaises(SpecError):
            validate_spec(spec)

    def test_banned_function_rejected(self):
        spec = load_spec(os.path.join(EXAMPLES, "multi_action_example_spec.json"))
        spec["functions"]["evil"] = "def evil(v):\n    return eval(v)"  # audit-ignore
        spec["actions"][2]["transform"] = "evil"
        with self.assertRaises(SpecError):
            validate_spec(spec)


class V2LiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="tb-v2-")
        cls.api_mod = load_fixture("mock_api.py")
        cls.rpc_mod = load_fixture("mock_rpc.py")
        cls.api_server, cls.api_port = start_server(cls.api_mod)
        cls.rpc_server, cls.rpc_port = start_server(cls.rpc_mod)
        # Generate the v2 example tool with fixture ports baked in.
        spec = spec_with_ports(
            os.path.join(EXAMPLES, "multi_action_example_spec.json"),
            cls.api_port, cls.rpc_port)
        cls.spec_path = write_json(spec, os.path.join(cls.tmp, "example_spec.json"))
        cls.tool = generate_tool.generate_v2(
            spec, cls.tmp, os.path.join(cls.tmp, "registry.json"))
        # Generate the v2 RPC checker against the mock RPC server.
        rpc_spec = spec_with_ports(
            os.path.join(EXAMPLES, "blockchain_rpc_checker_v2_spec.json"),
            cls.api_port, cls.rpc_port)
        rpc_spec["endpoint"] = "http://127.0.0.1:%d" % cls.rpc_port
        rpc_spec.pop("regression_tests", None)
        cls.rpc_spec_path = write_json(rpc_spec, os.path.join(cls.tmp, "rpc_spec.json"))
        cls.rpc_tool = generate_tool.generate_v2(
            rpc_spec, cls.tmp, os.path.join(cls.tmp, "registry.json"))

    @classmethod
    def tearDownClass(cls):
        cls.api_server.shutdown()
        cls.rpc_server.shutdown()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_lookup_parses_fields(self):
        rc, payload = run_tool(self.tool, {"action": "lookup", "city": "Paris"})
        self.assertEqual(rc, 0)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["data"]["city"], "Paris")
        self.assertEqual(payload["data"]["population"], 2140526)

    def test_pagination_collects_all_pages(self):
        rc, payload = run_tool(self.tool, {"action": "list-items"})
        self.assertEqual(rc, 0)
        self.assertEqual(payload["data"]["count"], 5)
        self.assertEqual(payload["data"]["pages"], 3)
        self.assertEqual([i["name"] for i in payload["data"]["items"]],
                         ["alpha", "bravo", "charlie", "delta", "echo"])

    def test_jsonrpc_chain_id_with_transform(self):
        rc, payload = run_tool(self.tool, {"action": "chain-id"})
        self.assertEqual(rc, 0)
        self.assertEqual(payload["data"], {"chain_id": 56, "chain_id_hex": "0x38"})

    def test_batch_balances(self):
        rc, payload = run_tool(self.tool, {"action": "balances", "items": [
            {"address": "0x55CF58E0fad43a00F550660002a38B0f426a0A33"},
            {"address": "0x5cB1B3Bb80a525F5D75979F3E1E49a5694954F12"},
        ]})
        self.assertEqual(rc, 0)
        self.assertEqual(payload["data"]["count"], 2)
        self.assertEqual(payload["data"]["items"][0]["balance_wei"], "426870916582533")

    def test_workflow_runs_conditioned_step(self):
        rc, payload = run_tool(self.tool, {"action": "city-then-chain", "city": "Paris"})
        self.assertEqual(rc, 0)
        self.assertTrue(payload["data"]["ok"])
        self.assertEqual(payload["data"]["steps"]["chain"]["data"]["chain_id"], 56)

    def test_workflow_skips_conditioned_step(self):
        rc, payload = run_tool(self.tool, {"action": "city-then-chain", "city": "Tokyo"})
        self.assertEqual(rc, 0)
        self.assertTrue(payload["data"]["steps"]["chain"]["skipped"])
        self.assertEqual(payload["data"]["steps"]["city"]["data"]["city"], "Tokyo")

    def test_workflow_on_error_continue(self):
        spec = load_spec(self.spec_path)
        spec["workflows"].append({
            "name": "fail-continue",
            "steps": [
                {"name": "bad", "action": "lookup", "input": {"city": "__missing__"},
                 "on_error": "continue"},
                {"name": "chain", "action": "chain-id", "input": {}},
            ],
        })
        path = write_json(spec, os.path.join(self.tmp, "fail_continue_spec.json"))
        tool = generate_tool.generate_v2(spec, self.tmp, os.path.join(self.tmp, "registry.json"))
        rc, payload = run_tool(tool, {"action": "fail-continue", "city": "Paris"})
        self.assertEqual(rc, 0)
        self.assertTrue(payload["data"]["ok"])
        self.assertFalse(payload["data"]["steps"]["bad"]["ok"])
        self.assertEqual(payload["data"]["steps"]["chain"]["data"]["chain_id"], 56)

    def test_workflow_on_error_stop(self):
        spec = load_spec(self.spec_path)
        spec["workflows"].append({
            "name": "fail-stop",
            "steps": [
                {"name": "bad", "action": "lookup", "input": {"city": "__missing__"}},
                {"name": "chain", "action": "chain-id", "input": {}},
            ],
        })
        path = write_json(spec, os.path.join(self.tmp, "fail_stop_spec.json"))
        tool = generate_tool.generate_v2(spec, self.tmp, os.path.join(self.tmp, "registry.json"))
        rc, payload = run_tool(tool, {"action": "fail-stop", "city": "Paris"})
        self.assertEqual(rc, 0)
        self.assertFalse(payload["data"]["ok"])
        self.assertNotIn("chain", payload["data"]["steps"])

    def test_rpc_checker_v2_chain_id(self):
        rc, payload = run_tool(self.rpc_tool, {"action": "chain-id"})
        self.assertEqual(rc, 0)
        self.assertEqual(payload["data"]["chain_id"], 56)
        self.assertEqual(payload["data"]["chain_name"], "BNB Smart Chain")

    def test_rpc_checker_v2_balance(self):
        rc, payload = run_tool(self.rpc_tool, {
            "action": "balance",
            "address": "0x55CF58E0fad43a00F550660002a38B0f426a0A33"})
        self.assertEqual(rc, 0)
        self.assertEqual(payload["data"]["balance_wei"], "426870916582533")

    def test_rpc_checker_v2_tx_status_mined(self):
        rc, payload = run_tool(self.rpc_tool, {
            "action": "tx-status", "tx-hash": "0x" + "ab" * 32})
        self.assertEqual(rc, 0)
        self.assertEqual(payload["data"]["steps"]["receipt"]["data"]["status"], "success")
        self.assertTrue(payload["data"]["steps"]["tx"]["skipped"])

    def test_rpc_checker_v2_tx_status_unknown(self):
        rc, payload = run_tool(self.rpc_tool, {
            "action": "tx-status", "tx-hash": "0x" + "00" * 32})
        self.assertEqual(rc, 0)
        self.assertIsNone(payload["data"]["steps"]["receipt"]["data"])
        self.assertIsNone(payload["data"]["steps"]["tx"]["data"])


class V2RegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="tb-v2-reg-")
        cls.api_mod = load_fixture("mock_api.py")
        cls.rpc_mod = load_fixture("mock_rpc.py")
        cls.api_server, cls.api_port = start_server(cls.api_mod)
        cls.rpc_server, cls.rpc_port = start_server(cls.rpc_mod)
        spec = spec_with_ports(
            os.path.join(EXAMPLES, "multi_action_example_spec.json"),
            cls.api_port, cls.rpc_port)
        cls.spec_path = write_json(spec, os.path.join(cls.tmp, "example_spec.json"))
        cls.tool = generate_tool.generate_v2(
            spec, cls.tmp, os.path.join(cls.tmp, "registry.json"))

    @classmethod
    def tearDownClass(cls):
        cls.api_server.shutdown()
        cls.rpc_server.shutdown()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_regression_all_pass(self):
        rc, out, err = run([sys.executable, os.path.join(SCRIPTS, "test_tool.py"),
                            self.tool, "--regression", "--spec", self.spec_path])
        report = json.loads(out)
        self.assertEqual(rc, 0, out)
        self.assertTrue(report["ok"])
        self.assertEqual(report["summary"]["regression"], 6)
        self.assertEqual(report["summary"]["failed"], 0)

    def test_regression_catches_wrong_expectation(self):
        spec = load_spec(self.spec_path)
        spec["regression_tests"][1]["expect"]["equals"] = 1
        bad_path = write_json(spec, os.path.join(self.tmp, "bad_spec.json"))
        rc, out, err = run([sys.executable, os.path.join(SCRIPTS, "test_tool.py"),
                            self.tool, "--regression", "--spec", bad_path])
        report = json.loads(out)
        self.assertEqual(rc, 1)
        self.assertFalse(report["ok"])
        self.assertEqual(report["summary"]["failed"], 1)


class V2AuditTests(unittest.TestCase):
    def test_audit_spec_unpinned_dep(self):
        spec = load_spec(os.path.join(EXAMPLES, "multi_action_example_spec.json"))
        spec["dependencies"] = [{"name": "requests", "version": "*"}]
        path = write_json(spec, os.path.join(tempfile.gettempdir(), "tb-unpinned-spec.json"))
        findings = audit_tool.audit_spec(path)
        self.assertTrue(any(f["category"] == "dep" for f in findings))

    def test_audit_spec_pinned_dep_clean(self):
        spec = load_spec(os.path.join(EXAMPLES, "multi_action_example_spec.json"))
        spec["dependencies"] = [{"name": "requests", "version": "==2.32.3"}]
        path = write_json(spec, os.path.join(tempfile.gettempdir(), "tb-pinned-spec.json"))
        self.assertEqual(audit_tool.audit_spec(path), [])

    def test_audit_spec_banned_function(self):
        spec = load_spec(os.path.join(EXAMPLES, "multi_action_example_spec.json"))
        spec["functions"]["evil"] = "def evil(v):\n    return eval(v)"  # audit-ignore
        path = write_json(spec, os.path.join(tempfile.gettempdir(), "tb-evil-spec.json"))
        findings = audit_tool.audit_spec(path)
        self.assertTrue(any("eval(" in f["content"] for f in findings))  # audit-ignore

    def test_generated_v2_tool_audits_clean(self):
        tmp = tempfile.mkdtemp(prefix="tb-v2-audit-")
        try:
            spec = load_spec(os.path.join(EXAMPLES, "multi_action_example_spec.json"))
            tool = generate_tool.generate_v2(spec, tmp, os.path.join(tmp, "registry.json"))
            findings, deps = audit_tool.audit_path(tool)
            self.assertEqual(findings, [])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class V2RegistryTests(unittest.TestCase):
    def test_verify_detects_change(self):
        tmp = tempfile.mkdtemp(prefix="tb-v2-verify-")
        try:
            reg = os.path.join(tmp, "registry.json")
            backup = os.path.join(tmp, "backups")
            spec = load_spec(os.path.join(EXAMPLES, "multi_action_example_spec.json"))
            tool = generate_tool.generate_v2(spec, tmp, reg)
            rc, out, err = run([sys.executable, os.path.join(SCRIPTS, "registry.py"),
                                "--registry", reg, "--backup-dir", backup,
                                "register", tool, "--spec",
                                os.path.join(EXAMPLES, "multi_action_example_spec.json")])
            self.assertEqual(rc, 0, err)
            rc, out, err = run([sys.executable, os.path.join(SCRIPTS, "registry.py"),
                                "--registry", reg, "verify"])
            self.assertEqual(rc, 0, out)
            self.assertIn("OK: all registered tools match", out)
            with open(tool, "a", encoding="utf-8") as fh:
                fh.write("\n# tampered\n")
            rc, out, err = run([sys.executable, os.path.join(SCRIPTS, "registry.py"),
                                "--registry", reg, "verify"])
            self.assertEqual(rc, 1)
            self.assertIn("CHANGED", out)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_rollback_restores_v2_tool(self):
        tmp = tempfile.mkdtemp(prefix="tb-v2-rb-")
        try:
            reg = os.path.join(tmp, "registry.json")
            backup = os.path.join(tmp, "backups")
            spec = load_spec(os.path.join(EXAMPLES, "multi_action_example_spec.json"))
            tool = generate_tool.generate_v2(spec, tmp, reg)
            run([sys.executable, os.path.join(SCRIPTS, "registry.py"),
                 "--registry", reg, "--backup-dir", backup,
                 "register", tool, "--spec",
                 os.path.join(EXAMPLES, "multi_action_example_spec.json")])
            v1_sha = registry_mod.sha256_file(tool)
            with open(tool, "a", encoding="utf-8") as fh:
                fh.write("\n# v2 change\n")
            run([sys.executable, os.path.join(SCRIPTS, "registry.py"),
                 "--registry", reg, "--backup-dir", backup,
                 "update", tool, "--spec",
                 os.path.join(EXAMPLES, "multi_action_example_spec.json")])
            rc, out, err = run([sys.executable, os.path.join(SCRIPTS, "registry.py"),
                                "--registry", reg, "--backup-dir", backup,
                                "rollback", "multi-action-example", "--version", "1"])
            self.assertEqual(rc, 0, err)
            self.assertEqual(registry_mod.sha256_file(tool), v1_sha)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class V2CompositionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="tb-v2-comp-")
        cls.api_mod = load_fixture("mock_api.py")
        cls.rpc_mod = load_fixture("mock_rpc.py")
        cls.api_server, cls.api_port = start_server(cls.api_mod)
        cls.rpc_server, cls.rpc_port = start_server(cls.rpc_mod)
        # Register weather-lookup (v1) against the mock, then compose it.
        wspec = spec_with_ports(
            os.path.join(EXAMPLES, "weather_lookup_spec.json"),
            cls.api_port, cls.rpc_port)
        cls.wspec_path = write_json(wspec, os.path.join(cls.tmp, "weather_spec.json"))
        cls.reg = os.path.join(cls.tmp, "registry.json")
        cls.weather_tool = generate_tool.generate(wspec, cls.tmp)
        rc, out, err = run([sys.executable, os.path.join(SCRIPTS, "registry.py"),
                            "--registry", cls.reg, "--backup-dir", os.path.join(cls.tmp, "backups"),
                            "register", cls.weather_tool, "--spec", cls.wspec_path])
        assert rc == 0, err
        # Composed v2 tool: workflow calls weather-lookup, then chain-id.
        spec = spec_with_ports(
            os.path.join(EXAMPLES, "multi_action_example_spec.json"),
            cls.api_port, cls.rpc_port)
        spec["name"] = "composed-example"
        spec["uses"] = [{"tool": "weather-lookup"}]
        spec["workflows"] = [{
            "name": "report",
            "steps": [
                {"name": "weather", "tool": "weather-lookup", "input": {"city": "{input.city}"}},
                {"name": "chain", "action": "chain-id", "input": {}},
            ],
        }]
        spec.pop("regression_tests", None)
        cls.spec_path = write_json(spec, os.path.join(cls.tmp, "composed_spec.json"))
        cls.tool = generate_tool.generate_v2(spec, cls.tmp, cls.reg)

    @classmethod
    def tearDownClass(cls):
        cls.api_server.shutdown()
        cls.rpc_server.shutdown()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_composed_workflow_calls_registered_tool(self):
        rc, payload = run_tool(self.tool, {"action": "report", "city": "Paris"})
        self.assertEqual(rc, 0, payload)
        self.assertTrue(payload["data"]["ok"])
        self.assertEqual(payload["data"]["steps"]["weather"]["data"]["result"]["city"], "Paris")
        self.assertEqual(payload["data"]["steps"]["chain"]["data"]["chain_id"], 56)

    def test_unregistered_uses_fails_generation(self):
        spec = load_spec(self.spec_path)
        spec["uses"] = [{"tool": "no-such-tool"}]
        spec["workflows"][0]["steps"][0]["tool"] = "no-such-tool"
        with self.assertRaises(SpecError):
            generate_tool.generate_v2(spec, self.tmp, self.reg)

    def test_mcp_exposes_per_action_tools(self):
        server_path = os.path.join(self.tmp, "mcp_server.py")
        rc, out, err = run([sys.executable, os.path.join(SCRIPTS, "make_mcp.py"),
                            "--spec", self.spec_path, "--tools-dir", self.tmp,
                            "--name", "v2-test", "--output", server_path])
        self.assertEqual(rc, 0, err)
        proc = subprocess.run(
            [sys.executable, server_path],
            input=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) + "\n",
            capture_output=True, text=True, timeout=30)
        lines = [json.loads(l) for l in proc.stdout.splitlines() if l.strip()]
        names = {t["name"] for r in lines for t in r.get("result", {}).get("tools", [])}
        self.assertIn("composed-example-report", names)
        self.assertIn("composed-example-chain-id", names)


class V2DependencyTests(unittest.TestCase):
    def test_pinned_dep_writes_requirements(self):
        tmp = tempfile.mkdtemp(prefix="tb-v2-dep-")
        try:
            spec = load_spec(os.path.join(EXAMPLES, "multi_action_example_spec.json"))
            spec["dependencies"] = [{"name": "requests", "version": "==2.32.3"}]
            generate_tool.generate_v2(spec, tmp, os.path.join(tmp, "registry.json"))
            req = os.path.join(tmp, "requirements-multi-action-example.txt")
            self.assertTrue(os.path.isfile(req))
            with open(req, encoding="utf-8") as fh:
                self.assertEqual(fh.read().strip(), "requests==2.32.3")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class V2BackwardCompatTests(unittest.TestCase):
    def test_v1_tool_generates_without_v2_markers(self):
        tmp = tempfile.mkdtemp(prefix="tb-v2-bc-")
        try:
            spec = load_spec(os.path.join(EXAMPLES, "weather_lookup_spec.json"))
            tool = generate_tool.generate(spec, tmp)
            with open(tool, encoding="utf-8") as fh:
                content = fh.read()
            self.assertNotIn("ACTIONS =", content)
            self.assertNotIn("WORKFLOWS =", content)
            self.assertIn("ENDPOINT = ", content)
            rc, out, err = run([sys.executable, os.path.join(SCRIPTS, "test_tool.py"), tool, "--mock"])
            self.assertEqual(rc, 0, out)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_check_env_reports_pip(self):
        sys.path.insert(0, SCRIPTS)
        import check_env
        report = check_env.inspect()
        self.assertIn("pip", report["runtimes"])


if __name__ == "__main__":
    unittest.main()
