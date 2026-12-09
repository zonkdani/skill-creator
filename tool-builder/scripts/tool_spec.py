#!/usr/bin/env python3
"""Shared helpers: load and validate a tool-builder JSON spec (stdlib only).

Version 1 specs (no "version" field, or "version": "1") behave exactly as
before. Version 2 specs add: multi-action tools, multi-step workflows with
conditions, JSON-RPC actions, pagination, batch requests, automatic response
parsing, pinned dependencies, reusable functions, tool composition ("uses"),
and regression tests.
"""

import json
import os
import re
import sys

NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
LANGUAGES = ("python", "bash", "javascript", "cli")
PARAM_TYPES = ("string", "integer", "number", "boolean", "object", "array")
HTTP_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
ACTION_KINDS = ("http", "jsonrpc")
PAGINATION_TYPES = ("offset", "cursor", "page")
ON_ERROR = ("stop", "continue")
# Dependency versions must be pinned: name==x.y.z (exact pin only).
PINNED_VERSION_RE = re.compile(r"^==[0-9][0-9A-Za-z.+\-_]*$")


class SpecError(ValueError):
    pass


def load_spec(path):
    if not os.path.isfile(path):
        raise SpecError(f"spec file not found: {path}")
    try:
        with open(path, encoding="utf-8") as fh:
            spec = json.load(fh)
    except json.JSONDecodeError as exc:
        raise SpecError(f"spec is not valid JSON: {exc}")
    validate_spec(spec, source=path)
    return spec


def _check_name(value, source, what):
    if not value or not NAME_RE.match(str(value)) or len(str(value)) > 64:
        raise SpecError(
            f"{source}: {what} must be 1-64 chars of lowercase alphanumerics and single hyphens"
        )


def _check_params(params, source):
    if not isinstance(params, list):
        raise SpecError(f"{source}: 'parameters' must be a list")
    seen = set()
    for p in params:
        if not isinstance(p, dict) or not p.get("name") or not NAME_RE.match(str(p["name"])):
            raise SpecError(f"{source}: each parameter needs a valid 'name'")
        if p["name"] in seen:
            raise SpecError(f"{source}: duplicate parameter '{p['name']}'")
        seen.add(p["name"])
        if p.get("type", "string") not in PARAM_TYPES:
            raise SpecError(f"{source}: parameter '{p['name']}' has invalid type '{p.get('type')}'")
    return seen


def _check_limits(spec, source):
    timeout = spec.get("timeout_seconds", 30)
    retries = spec.get("max_retries", 3)
    max_bytes = spec.get("max_response_bytes", 1_048_576)
    if not (1 <= int(timeout) <= 600):
        raise SpecError(f"{source}: 'timeout_seconds' must be 1-600")
    if not (0 <= int(retries) <= 10):
        raise SpecError(f"{source}: 'max_retries' must be 0-10")
    if not (1024 <= int(max_bytes) <= 100 * 1024 * 1024):
        raise SpecError(f"{source}: 'max_response_bytes' must be 1024-104857600")
    auth = spec.get("auth_env_var")
    if auth and not re.match(r"^[A-Z_][A-Z0-9_]*$", str(auth)):
        raise SpecError(f"{source}: 'auth_env_var' must be an uppercase env var name")


def _check_pagination(pagination, source):
    if not isinstance(pagination, dict):
        raise SpecError(f"{source}: 'pagination' must be an object")
    ptype = pagination.get("type", "offset")
    if ptype not in PAGINATION_TYPES:
        raise SpecError(f"{source}: pagination 'type' must be one of {', '.join(PAGINATION_TYPES)}")
    if not pagination.get("param") or not NAME_RE.match(str(pagination["param"])):
        raise SpecError(f"{source}: pagination needs a valid 'param' name")
    if not pagination.get("result_path") or not isinstance(pagination["result_path"], str):
        raise SpecError(f"{source}: pagination needs a 'result_path' string")
    max_pages = pagination.get("max_pages", 10)
    if not (1 <= int(max_pages) <= 100):
        raise SpecError(f"{source}: pagination 'max_pages' must be 1-100")
    page_size = pagination.get("page_size", 50)
    if not (1 <= int(page_size) <= 1000):
        raise SpecError(f"{source}: pagination 'page_size' must be 1-1000")


def _check_action(action, source, top_params):
    if not isinstance(action, dict):
        raise SpecError(f"{source}: each action must be an object")
    _check_name(action.get("name", ""), source, "action 'name'")
    kind = action.get("kind", "http")
    if kind not in ACTION_KINDS:
        raise SpecError(f"{source}: action kind must be one of {', '.join(ACTION_KINDS)}")
    if kind == "jsonrpc":
        if not action.get("rpc_method") or not isinstance(action["rpc_method"], str):
            raise SpecError(f"{source}: jsonrpc actions need a 'rpc_method' string")
        if "rpc_params" in action and not isinstance(action["rpc_params"], list):
            raise SpecError(f"{source}: 'rpc_params' must be a list")
    else:
        method = action.get("method", "GET")
        if method not in HTTP_METHODS:
            raise SpecError(f"{source}: action method must be one of {', '.join(HTTP_METHODS)}")
    params = action.get("parameters", [])
    _check_params(params, source)
    for req in action.get("requires", []):
        if req not in top_params and req not in {p["name"] for p in params}:
            raise SpecError(f"{source}: action requires unknown parameter '{req}'")
    if "result_path" in action and not isinstance(action["result_path"], str):
        raise SpecError(f"{source}: 'result_path' must be a string")
    if "fields" in action:
        if not isinstance(action["fields"], dict) or not all(
            isinstance(v, str) for v in action["fields"].values()
        ):
            raise SpecError(f"{source}: 'fields' must map names to dot-path strings")
    if "pagination" in action:
        _check_pagination(action["pagination"], source)
    if "batch" in action:
        batch = action["batch"]
        if not isinstance(batch, dict) or batch.get("enabled") is not True:
            raise SpecError(f"{source}: 'batch' must be an object with 'enabled': true")
        max_items = batch.get("max_items", 100)
        if not (1 <= int(max_items) <= 1000):
            raise SpecError(f"{source}: batch 'max_items' must be 1-1000")
    if "transform" in action and not isinstance(action["transform"], str):
        raise SpecError(f"{source}: 'transform' must name a function declared in 'functions'")


def _check_condition(condition, source):
    if not isinstance(condition, dict) or not condition.get("field"):
        raise SpecError(f"{source}: condition needs a 'field' string")
    ops = [k for k in ("equals", "not_equals", "exists") if k in condition]
    if len(ops) != 1:
        raise SpecError(f"{source}: condition needs exactly one of 'equals', 'not_equals', 'exists'")
    if "exists" in condition and not isinstance(condition["exists"], bool):
        raise SpecError(f"{source}: condition 'exists' must be true or false")


def _check_workflow(steps, source, action_names, tool_names):
    if not isinstance(steps, list) or not steps:
        raise SpecError(f"{source}: workflow 'steps' must be a non-empty list")
    seen = set()
    for step in steps:
        if not isinstance(step, dict):
            raise SpecError(f"{source}: each workflow step must be an object")
        _check_name(step.get("name", ""), source, "workflow step 'name'")
        if step["name"] in seen:
            raise SpecError(f"{source}: duplicate workflow step '{step['name']}'")
        seen.add(step["name"])
        target = step.get("action")
        tool = step.get("tool")
        if bool(target) == bool(tool):
            raise SpecError(f"{source}: workflow step needs exactly one of 'action' or 'tool'")
        if target and target not in action_names:
            raise SpecError(f"{source}: workflow step references unknown action '{target}'")
        if tool and tool not in tool_names:
            raise SpecError(f"{source}: workflow step references unknown tool '{tool}' (not in 'uses')")
        if "input" in step and not isinstance(step["input"], dict):
            raise SpecError(f"{source}: workflow step 'input' must be an object")
        if "condition" in step:
            _check_condition(step["condition"], source)
        if step.get("on_error", "stop") not in ON_ERROR:
            raise SpecError(f"{source}: workflow step 'on_error' must be 'stop' or 'continue'")


def _check_dependencies(dependencies, source):
    if not isinstance(dependencies, list):
        raise SpecError(f"{source}: 'dependencies' must be a list")
    for dep in dependencies:
        if not isinstance(dep, dict) or not dep.get("name"):
            raise SpecError(f"{source}: each dependency needs a 'name'")
        version = dep.get("version", "")
        if not PINNED_VERSION_RE.match(str(version)):
            raise SpecError(
                f"{source}: dependency '{dep['name']}' must be pinned with an exact version "
                f"(e.g. '==2.32.3'), got '{version}'"
            )


def _check_functions(functions, source):
    if not isinstance(functions, dict):
        raise SpecError(f"{source}: 'functions' must be an object mapping names to code")
    fn_re = re.compile(r"^[a-z_][a-z0-9_]*$")
    banned = ("import os", "import sys", "import subprocess", "import socket", "eval(",  # audit-ignore
              "exec(", "open(", "__import__", "os.", "sys.", "subprocess.")
    for name, code in functions.items():
        if not name or not fn_re.match(str(name)) or len(str(name)) > 64:
            raise SpecError(f"{source}: function name '{name}' must be a valid Python identifier (lowercase, underscores)")
        if not isinstance(code, str) or not code.strip().startswith("def %s(" % name):
            raise SpecError(f"{source}: function '{name}' must be a 'def {name}(...)' block")
        for token in banned:
            if token in code:
                raise SpecError(f"{source}: function '{name}' uses banned pattern '{token}'")


def _check_regression_tests(tests, source):
    if not isinstance(tests, list):
        raise SpecError(f"{source}: 'regression_tests' must be a list")
    for test in tests:
        if not isinstance(test, dict) or not test.get("name") or not isinstance(test.get("input"), dict):
            raise SpecError(f"{source}: each regression test needs a 'name' and an 'input' object")
        expect = test.get("expect", {})
        if not isinstance(expect, dict) or "ok" not in expect:
            raise SpecError(f"{source}: regression test '{test['name']}' needs 'expect.ok'")


def validate_spec(spec, source="<spec>"):
    if not isinstance(spec, dict):
        raise SpecError(f"{source}: spec must be a JSON object")
    version = str(spec.get("version", "1"))
    if version not in ("1", "2"):
        raise SpecError(f"{source}: 'version' must be '1' or '2'")
    _check_name(spec.get("name", ""), source, "'name'")
    if not spec.get("description"):
        raise SpecError(f"{source}: 'description' is required")
    lang = spec.get("language", "python")
    if lang not in LANGUAGES:
        raise SpecError(f"{source}: 'language' must be one of {', '.join(LANGUAGES)}")
    if lang in ("python", "cli") and not spec.get("endpoint") and not spec.get("command"):
        if not spec.get("actions"):
            raise SpecError(f"{source}: python/cli tools need an 'endpoint' (HTTP), 'command' (local), or v2 'actions'")
    top_params = _check_params(spec.get("parameters", []), source)
    _check_limits(spec, source)
    if version == "1":
        return spec
    # ---- version 2 only ----
    action_names = set()
    for action in spec.get("actions", []):
        _check_action(action, source, top_params)
        if action["name"] in action_names:
            raise SpecError(f"{source}: duplicate action '{action['name']}'")
        action_names.add(action["name"])
        if action.get("kind", "http") == "http" and not action.get("endpoint") and not spec.get("endpoint"):
            raise SpecError(f"{source}: http action '{action['name']}' needs an 'endpoint' (action or spec level)")
    tool_names = {u.get("tool") for u in spec.get("uses", []) if isinstance(u, dict)}
    workflow_names = set()
    for flow in spec.get("workflows", []):
        if not isinstance(flow, dict) or not flow.get("name"):
            raise SpecError(f"{source}: each workflow needs a 'name'")
        _check_name(flow["name"], source, "workflow 'name'")
        if flow["name"] in action_names or flow["name"] in workflow_names:
            raise SpecError(f"{source}: duplicate action/workflow name '{flow['name']}'")
        workflow_names.add(flow["name"])
        _check_workflow(flow.get("steps", []), source, action_names, tool_names)
    if "uses" in spec:
        if not isinstance(spec["uses"], list):
            raise SpecError(f"{source}: 'uses' must be a list")
        for use in spec["uses"]:
            if not isinstance(use, dict) or not use.get("tool"):
                raise SpecError(f"{source}: each 'uses' entry needs a 'tool' name")
            _check_name(use["tool"], source, "'uses' tool name")
    if "dependencies" in spec:
        _check_dependencies(spec["dependencies"], source)
    if "functions" in spec:
        _check_functions(spec["functions"], source)
    for action in spec.get("actions", []):
        transform = action.get("transform")
        if transform and transform not in spec.get("functions", {}):
            raise SpecError(f"{source}: action '{action['name']}' transform '{transform}' is not declared in 'functions'")
    if "regression_tests" in spec:
        _check_regression_tests(spec["regression_tests"], source)
    return spec


def spec_schema(spec):
    """Build a JSON-schema-flavored input schema from a spec, for validation and MCP tools/list."""
    props = {}
    required = []
    for p in spec.get("parameters", []):
        prop = {"type": p.get("type", "string"), "description": p.get("description", "")}
        if "default" in p:
            prop["default"] = p["default"]
        props[p["name"]] = prop
        if p.get("required"):
            required.append(p["name"])
    if str(spec.get("version", "1")) == "2" and (spec.get("actions") or spec.get("workflows")):
        props["action"] = {"type": "string", "description": "Action or workflow name to run"}
        required.append("action")
    return {
        "type": "object",
        "properties": props,
        "required": required,
        "additionalProperties": False,
    }


def validate_input(schema, data):
    """Minimal JSON-schema validation for generated tools. Returns list of errors."""
    errors = []
    if not isinstance(data, dict):
        return ["input must be a JSON object"]
    props = schema.get("properties", {})
    for key in data:
        if schema.get("additionalProperties") is False and key not in props:
            errors.append(f"unexpected field '{key}'")
    for req in schema.get("required", []):
        if req not in data:
            errors.append(f"missing required field '{req}'")
    for key, value in data.items():
        if key not in props:
            continue
        ptype = props[key].get("type", "string")
        ok = {
            "string": lambda v: isinstance(v, str),
            "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
            "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
            "boolean": lambda v: isinstance(v, bool),
            "object": lambda v: isinstance(v, dict),
            "array": lambda v: isinstance(v, list),
        }[ptype](value)
        if not ok:
            errors.append(f"field '{key}' must be of type {ptype}")
    return errors


def emit_result(payload):
    """Structured JSON output contract used by all generated tools."""
    print(json.dumps(payload, indent=2, sort_keys=True))


def emit_error(message, code="error", **extra):
    emit_result({"ok": False, "error": {"code": code, "message": message, **extra}})
    return 1


if __name__ == "__main__":
    try:
        spec = load_spec(sys.argv[1])
        print(json.dumps({"ok": True, "name": spec["name"], "input_schema": spec_schema(spec)}, indent=2))
    except SpecError as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(2)
