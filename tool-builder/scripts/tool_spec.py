#!/usr/bin/env python3
"""Shared helpers: load and validate a tool-builder JSON spec (stdlib only)."""

import json
import os
import re
import sys

NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
LANGUAGES = ("python", "bash", "javascript", "cli")
PARAM_TYPES = ("string", "integer", "number", "boolean", "object", "array")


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


def validate_spec(spec, source="<spec>"):
    if not isinstance(spec, dict):
        raise SpecError(f"{source}: spec must be a JSON object")
    name = spec.get("name", "")
    if not name or not NAME_RE.match(name) or len(name) > 64:
        raise SpecError(f"{source}: 'name' must be 1-64 chars of lowercase alphanumerics and single hyphens")
    if not spec.get("description"):
        raise SpecError(f"{source}: 'description' is required")
    lang = spec.get("language", "python")
    if lang not in LANGUAGES:
        raise SpecError(f"{source}: 'language' must be one of {', '.join(LANGUAGES)}")
    if lang in ("python", "cli") and not spec.get("endpoint") and not spec.get("command"):
        raise SpecError(f"{source}: python/cli tools need an 'endpoint' (HTTP) or 'command' (local)")
    params = spec.get("parameters", [])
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
