#!/usr/bin/env python3
"""Sandboxed unit + integration testing for generated tools.

Unit checks run the tool's --self-test and input-validation paths with no
network. Integration checks run the tool against a loopback mock API started
from tests/fixtures/mock_api.py. Every execution is a subprocess with a hard
timeout, a temp working directory, and a scrubbed environment (credential-like
variables removed).
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, "..", "tests", "fixtures")
MOCK_API = os.path.join(FIXTURES, "mock_api.py")
DEFAULT_TIMEOUT = 30
SECRET_ENV_RE = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|PRIVATE)", re.IGNORECASE)


def scrubbed_env():
    return {k: v for k, v in os.environ.items() if not SECRET_ENV_RE.search(k)}


def run_sandboxed(argv, timeout=DEFAULT_TIMEOUT, input_text=None):
    with tempfile.TemporaryDirectory() as cwd:
        try:
            proc = subprocess.run(
                argv, input=input_text, capture_output=True, text=True,
                timeout=timeout, cwd=cwd, env=scrubbed_env(),
            )
            return proc.returncode, proc.stdout, proc.stderr
        except subprocess.TimeoutExpired:
            return 124, "", "timeout after %ds" % timeout


def start_mock_api(port=0):
    import http.server
    import importlib.util
    spec = importlib.util.spec_from_file_location("mock_api", MOCK_API)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    server = mod.make_server(port)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, server.server_address[1]


def tool_command(tool_path, extra_args, input_text=None):
    if tool_path.endswith(".py"):
        argv = [sys.executable, tool_path] + extra_args
    elif tool_path.endswith(".sh"):
        argv = ["bash", tool_path] + extra_args
    elif tool_path.endswith(".js"):
        argv = ["node", tool_path] + extra_args
    else:
        argv = [tool_path] + extra_args
    return run_sandboxed(argv, input_text=input_text)


def unit_checks(tool_path):
    results = []
    rc, out, err = tool_command(tool_path, ["--self-test"])
    results.append(("self-test", rc == 0 and '"ok": true' in out, (out or err).strip()[:300]))
    rc, out, err = tool_command(tool_path, ["--input", '{"definitely_not_a_field": 1}'])
    ok = rc == 2 and '"ok": false' in out
    results.append(("rejects-unknown-field", ok, (out or err).strip()[:300]))
    rc, out, err = tool_command(tool_path, ["--input", "not json"])
    ok = rc == 2 and '"ok": false' in out
    results.append(("rejects-bad-json", ok, (out or err).strip()[:300]))
    rc, out, err = tool_command(tool_path, [], input_text="")
    ok = rc == 2 and '"ok": false' in out
    results.append(("rejects-empty-input", ok, (out or err).strip()[:300]))
    return results


def integration_checks(tool_path, endpoint, port):
    results = []
    spec = os.environ.get("TOOL_BUILDER_TEST_INPUT", '{"city": "Paris"}')
    rc, out, err = tool_command(tool_path, ["--input", spec])
    ok = rc == 0 and '"ok": true' in out
    results.append(("happy-path-json", ok, (out or err).strip()[:300]))
    if ok:
        try:
            payload = json.loads(out)
            results.append(("structured-output", isinstance(payload.get("data"), (dict, list)) and payload.get("tool"), out.strip()[:200]))
        except json.JSONDecodeError:
            results.append(("structured-output", False, out.strip()[:200]))
    rc, out, err = tool_command(tool_path, ["--input", '{"city": "__missing__"}'])
    ok = rc in (0, 1) and '"ok"' in out
    results.append(("error-path-json", ok, (out or err).strip()[:300]))
    return results


def main():
    parser = argparse.ArgumentParser(description="Run sandboxed unit/integration tests for a generated tool.")
    parser.add_argument("tool", help="Path to the generated tool")
    parser.add_argument("--mock", action="store_true", help="Start the loopback mock API and run integration checks against it")
    parser.add_argument("--endpoint", help="Override the endpoint baked into the tool (rewrites a temp copy)")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT, help="Per-run subprocess timeout (s)")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    tool_path = os.path.abspath(args.tool)
    if not os.path.isfile(tool_path):
        print(f"error: tool not found: {tool_path}", file=sys.stderr)
        return 2

    server = None
    port = None
    target = tool_path
    if args.mock or args.endpoint:
        server, port = start_mock_api()
        endpoint = args.endpoint or f"http://127.0.0.1:{port}/v1/lookup"
        with open(tool_path, encoding="utf-8") as fh:
            content = fh.read()
        with tempfile.NamedTemporaryFile("w", suffix=os.path.splitext(tool_path)[1], delete=False) as tmp:
            tmp.write(re.sub(r'ENDPOINT = "[^"]*"', 'ENDPOINT = "%s"' % endpoint, content))
            target = tmp.name
        os.chmod(target, 0o755)

    report = {"tool": tool_path, "unit": [], "integration": []}
    for name, ok, detail in unit_checks(target):
        report["unit"].append({"name": name, "ok": bool(ok), "detail": detail if (args.verbose or not ok) else ""})
    if args.mock or args.endpoint:
        endpoint = args.endpoint or f"http://127.0.0.1:{port}/v1/lookup"
        for name, ok, detail in integration_checks(target, endpoint, port):
            report["integration"].append({"name": name, "ok": bool(ok), "detail": detail if (args.verbose or not ok) else ""})
    if server:
        server.shutdown()
    if os.path.exists(target) and target != tool_path:
        os.unlink(target)

    failed = [c for group in ("unit", "integration") for c in report[group] if not c["ok"]]
    report["ok"] = not failed
    report["summary"] = {"unit": len(report["unit"]), "integration": len(report["integration"]), "failed": len(failed)}
    print(json.dumps(report, indent=2))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
