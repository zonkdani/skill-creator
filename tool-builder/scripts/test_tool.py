#!/usr/bin/env python3
"""Sandboxed unit + integration + regression testing for generated tools.

Unit checks run the tool's --self-test and input-validation paths with no
network. Integration checks run the tool against a loopback mock API started
from tests/fixtures/mock_api.py. Regression checks run the spec's
regression_tests cases (v2) against the tool and compare structured output.
Every execution is a subprocess with a hard timeout, a temp working
directory, and a scrubbed environment (credential-like variables removed).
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

sys.path.insert(0, HERE)
from tool_spec import SpecError, load_spec  # noqa: E402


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


def get_path(obj, path):
    """Dot-path lookup with [n] indexes. Returns (found, value)."""
    cur = obj
    for part in str(path).split("."):
        m = re.match(r"^([^\[\]]+)(?:\[(\d+)\])?$", part)
        if not m:
            return False, None
        key, idx = m.group(1), m.group(2)
        if isinstance(cur, dict) and key in cur:
            cur = cur[key]
        else:
            return False, None
        if idx is not None:
            if isinstance(cur, list) and int(idx) < len(cur):
                cur = cur[int(idx)]
            else:
                return False, None
    return True, cur


def regression_checks(tool_path, spec):
    """Run the spec's regression_tests against the tool (v2)."""
    results = []
    for case in spec.get("regression_tests", []):
        name = case.get("name", "?")
        expect = case.get("expect", {})
        rc, out, err = tool_command(tool_path, ["--input", json.dumps(case["input"])])
        try:
            payload = json.loads(out)
        except json.JSONDecodeError:
            results.append((name, False, "tool produced non-JSON output: %s" % (out or err).strip()[:200]))
            continue
        problems = []
        if payload.get("ok") != expect.get("ok"):
            problems.append("expected ok=%s, got ok=%s" % (expect.get("ok"), payload.get("ok")))
        if "data_path" in expect:
            found, value = get_path(payload, expect["data_path"])
            if "exists" in expect:
                if found != expect["exists"]:
                    problems.append("data_path '%s' exists=%s, expected %s" % (expect["data_path"], found, expect["exists"]))
            elif not found:
                problems.append("data_path '%s' not found" % expect["data_path"])
            elif "equals" in expect and value != expect["equals"]:
                problems.append("data_path '%s' = %r, expected %r" % (expect["data_path"], value, expect["equals"]))
            elif "min" in expect and not (isinstance(value, (int, float)) and value >= expect["min"]):
                problems.append("data_path '%s' = %r, expected >= %r" % (expect["data_path"], value, expect["min"]))
        if "error_code" in expect:
            got = (payload.get("error") or {}).get("code")
            if got != expect["error_code"]:
                problems.append("error_code = %r, expected %r" % (got, expect["error_code"]))
        results.append((name, not problems, "; ".join(problems) if problems else ""))
    return results


def main():
    parser = argparse.ArgumentParser(description="Run sandboxed unit/integration/regression tests for a generated tool.")
    parser.add_argument("tool", help="Path to the generated tool")
    parser.add_argument("--mock", action="store_true", help="Start the loopback mock API and run integration checks against it")
    parser.add_argument("--endpoint", help="Override the endpoint baked into the tool (rewrites a temp copy)")
    parser.add_argument("--regression", action="store_true", help="Run the spec's regression_tests cases (v2; needs --spec)")
    parser.add_argument("--spec", help="Tool spec JSON (for --regression)")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT, help="Per-run subprocess timeout (s)")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    tool_path = os.path.abspath(args.tool)
    if not os.path.isfile(tool_path):
        print(f"error: tool not found: {tool_path}", file=sys.stderr)
        return 2

    spec = None
    if args.regression:
        if not args.spec:
            print("error: --regression needs --spec", file=sys.stderr)
            return 2
        try:
            spec = load_spec(args.spec)
        except SpecError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        if not spec.get("regression_tests"):
            print("error: spec has no 'regression_tests'", file=sys.stderr)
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

    report = {"tool": tool_path, "unit": [], "integration": [], "regression": []}
    for name, ok, detail in unit_checks(target):
        report["unit"].append({"name": name, "ok": bool(ok), "detail": detail if (args.verbose or not ok) else ""})
    if args.mock or args.endpoint:
        endpoint = args.endpoint or f"http://127.0.0.1:{port}/v1/lookup"
        for name, ok, detail in integration_checks(target, endpoint, port):
            report["integration"].append({"name": name, "ok": bool(ok), "detail": detail if (args.verbose or not ok) else ""})
    if args.regression:
        for name, ok, detail in regression_checks(target, spec):
            report["regression"].append({"name": name, "ok": bool(ok), "detail": detail if (args.verbose or not ok) else ""})
    if server:
        server.shutdown()
    if os.path.exists(target) and target != tool_path:
        os.unlink(target)

    failed = [c for group in ("unit", "integration", "regression") for c in report[group] if not c["ok"]]
    report["ok"] = not failed
    report["summary"] = {"unit": len(report["unit"]), "integration": len(report["integration"]),
                         "regression": len(report["regression"]), "failed": len(failed)}
    print(json.dumps(report, indent=2))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
