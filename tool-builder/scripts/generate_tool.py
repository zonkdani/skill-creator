#!/usr/bin/env python3
"""Generate a functional tool (python/bash/javascript/cli) from a JSON tool spec.

Version 1 specs render through the original single-request templates (output
is byte-identical to v1). Version 2 specs (multi-action, workflows, JSON-RPC,
pagination, batch, response parsing, dependencies, functions, composition)
render through templates/tool_multi_action.py.tmpl (python only).
"""

import argparse
import json
import os
import re
import stat
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tool_spec import SpecError, load_spec, validate_spec  # noqa: E402

TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "templates")
TEMPLATES = {
    "python": "tool_python.py.tmpl",
    "bash": "tool_bash.sh.tmpl",
    "javascript": "tool_javascript.js.tmpl",
    "cli": "tool_cli.py.tmpl",
}
EXTENSIONS = {"python": ".py", "bash": ".sh", "javascript": ".js", "cli": ".py"}
MULTI_ACTION_TEMPLATE = "tool_multi_action.py.tmpl"


def py_literal(obj):
    """Render a JSON-loaded object as a Python literal (True/False/None)."""
    return repr(obj)


def render(spec, template_path):
    with open(template_path, encoding="utf-8") as fh:
        text = fh.read()
    params = {p["name"]: p for p in spec.get("parameters", [])}
    required = [p["name"] for p in spec.get("parameters", []) if p.get("required")]
    is_py = template_path.endswith(("tool_python.py.tmpl", "tool_cli.py.tmpl"))
    dump = py_literal if is_py else lambda o: json.dumps(o, sort_keys=True)
    replacements = {
        "__TOOL_NAME__": spec["name"],
        "__TOOL_DESCRIPTION__": spec["description"].replace("\n", " "),
        "__ENDPOINT__": spec.get("endpoint", ""),
        "__METHOD__": spec.get("method", "GET").upper(),
        "__TIMEOUT__": str(int(spec.get("timeout_seconds", 30))),
        "__MAX_RETRIES__": str(int(spec.get("max_retries", 3))),
        "__MAX_BYTES__": str(int(spec.get("max_response_bytes", 1048576))),
        "__AUTH_ENV_VAR__": spec.get("auth_env_var", ""),
        "__PARAMETERS_JSON__": dump(params),
        "__REQUIRED_JSON__": dump(required),
        "__HEADERS_JSON__": dump(spec.get("headers", {})),
        "__COMMAND_JSON__": dump(spec.get("command", [])),
        "__ALLOW_DESTRUCTIVE__": "True" if spec.get("allow_destructive") else "False",
    }
    for token, value in replacements.items():
        text = text.replace(token, value)
    leftover = re.findall(r"__[A-Z_]+__", text)
    if leftover:
        raise SpecError("unresolved template tokens: %s" % sorted(set(leftover)))
    return text


def is_v2(spec):
    return str(spec.get("version", "1")) == "2" or bool(spec.get("actions") or spec.get("workflows"))


def default_registry_path():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "registry.json")


def resolve_uses(spec, registry_path):
    """Resolve 'uses' tool names to absolute paths from the registry."""
    uses = {}
    entries = spec.get("uses", [])
    if not entries:
        return uses
    registry = {}
    if os.path.isfile(registry_path):
        with open(registry_path, encoding="utf-8") as fh:
            registry = json.load(fh)
    tools = registry.get("tools", {})
    for entry in entries:
        name = entry["tool"]
        record = tools.get(name)
        if not record or not record.get("versions"):
            raise SpecError("composed tool '%s' is not registered (check 'uses')" % name)
        current = record["versions"][-1]
        path = current.get("path", "")
        if not path or not os.path.isfile(path):
            raise SpecError("composed tool '%s' path is missing: %s" % (name, path))
        uses[name] = os.path.abspath(path)
        if entry.get("as"):
            uses[entry["as"]] = os.path.abspath(path)
    return uses


def render_v2(spec, template_path, uses):
    with open(template_path, encoding="utf-8") as fh:
        text = fh.read()
    functions = spec.get("functions", {})
    functions_code = "\n\n".join(functions.values()) if functions else ""
    replacements = {
        "__TOOL_NAME_JSON__": json.dumps(spec["name"]),
        "__DESCRIPTION_JSON__": json.dumps(spec["description"].replace("\n", " ")),
        "__ENDPOINT_JSON__": json.dumps(spec.get("endpoint", "")),
        "__METHOD_JSON__": json.dumps(spec.get("method", "GET").upper()),
        "__TIMEOUT_SECONDS__": str(int(spec.get("timeout_seconds", 30))),
        "__MAX_RETRIES__": str(int(spec.get("max_retries", 3))),
        "__MAX_RESPONSE_BYTES__": str(int(spec.get("max_response_bytes", 1048576))),
        "__AUTH_ENV_VAR_JSON__": json.dumps(spec.get("auth_env_var", "")),
        "__SPEC_JSON__": py_literal(spec),
        "__USES_JSON__": py_literal(uses),
        "__FUNCTIONS_CODE__": functions_code,
        "__FUNCTIONS_CODE_JSON__": json.dumps(functions_code),
    }
    for token, value in replacements.items():
        text = text.replace(token, value)
    leftover = re.findall(r"__[A-Z_]+__", text)
    if leftover:
        raise SpecError("unresolved template tokens: %s" % sorted(set(leftover)))
    return text


def write_requirements(spec, output_dir):
    """Write a pinned requirements.txt for declared dependencies (v2 only)."""
    deps = spec.get("dependencies", [])
    if not deps:
        return None
    path = os.path.join(output_dir, "requirements-%s.txt" % spec["name"])
    with open(path, "w", encoding="utf-8") as fh:
        for dep in deps:
            fh.write("%s%s\n" % (dep["name"], dep["version"]))
    return path


def generate_v2(spec, output_dir, registry_path):
    if spec.get("language", "python") != "python":
        raise SpecError("v2 multi-action generation is python-only (spec language is '%s')" % spec.get("language"))
    uses = resolve_uses(spec, registry_path)
    template_path = os.path.join(TEMPLATE_DIR, MULTI_ACTION_TEMPLATE)
    code = render_v2(spec, template_path, uses)
    # The generated file must at least compile; syntax errors are a generator bug.
    compile(code, spec["name"], "exec")
    os.makedirs(output_dir, exist_ok=True)
    out_path = os.path.join(output_dir, spec["name"] + ".py")
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(code)
    os.chmod(out_path, os.stat(out_path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    req_path = write_requirements(spec, output_dir)
    docs_dir = os.path.join(output_dir, "docs")
    os.makedirs(docs_dir, exist_ok=True)
    doc = usage_doc_v2(spec, out_path, req_path)
    with open(os.path.join(docs_dir, spec["name"] + ".md"), "w", encoding="utf-8") as fh:
        fh.write(doc)
    return out_path


def generate(spec, output_dir):
    lang = spec.get("language", "python")
    template_path = os.path.join(TEMPLATE_DIR, TEMPLATES[lang])
    code = render(spec, template_path)
    os.makedirs(output_dir, exist_ok=True)
    out_path = os.path.join(output_dir, spec["name"] + EXTENSIONS[lang])
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(code)
    os.chmod(out_path, os.stat(out_path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    docs_dir = os.path.join(output_dir, "docs")
    os.makedirs(docs_dir, exist_ok=True)
    example = {p["name"]: p.get("default", _example_value(p)) for p in spec.get("parameters", [])}
    doc = usage_doc(spec, out_path, example)
    with open(os.path.join(docs_dir, spec["name"] + ".md"), "w", encoding="utf-8") as fh:
        fh.write(doc)
    return out_path


def _example_value(p):
    return {"string": "example", "integer": 1, "number": 1.0, "boolean": True, "object": {}, "array": []}[p.get("type", "string")]


def usage_doc(spec, tool_path, example):
    lang = spec.get("language", "python")
    invoke = {
        "python": "python3 %s --input '%s'" % (tool_path, json.dumps(example)),
        "bash": "bash %s '%s'" % (tool_path, json.dumps(example)),
        "javascript": "node %s --input '%s'" % (tool_path, json.dumps(example)),
        "cli": "python3 %s --input '%s'" % (tool_path, json.dumps(example)),
    }[lang]
    params_md = "\n".join(
        "- `%s` (%s%s): %s" % (p["name"], p.get("type", "string"), ", required" if p.get("required") else "",
                               p.get("description", ""))
        for p in spec.get("parameters", [])
    ) or "- none"
    auth = spec.get("auth_env_var", "")
    return f"""# {spec['name']}

{spec['description']}

- Language: `{lang}`
- Method: `{spec.get('method', 'GET')}` Endpoint: `{spec.get('endpoint', spec.get('command', ''))}`
- Timeout: {spec.get('timeout_seconds', 30)}s, retries: {spec.get('max_retries', 3)}, max response: {spec.get('max_response_bytes', 1048576)} bytes
{f"- Auth: bearer token read from the `{auth}` environment variable (never embedded)." if auth else "- Auth: none."}

## Parameters

{params_md}

## Usage

```
{invoke}
```

Input may also be piped on stdin. Output is structured JSON:
`{{"ok": true, "tool": ..., "status": ..., "data": ...}}` or
`{{"ok": false, "error": {{"code": ..., "message": ...}}}}`.

Self-test (no network): `python3 {tool_path} --self-test` (or `bash`/`node` equivalent).
"""


def usage_doc_v2(spec, tool_path, req_path):
    params_md = "\n".join(
        "- `%s` (%s%s): %s" % (p["name"], p.get("type", "string"), ", required" if p.get("required") else "",
                               p.get("description", ""))
        for p in spec.get("parameters", [])
    ) or "- none"
    actions_md = "\n".join(
        "- `%s` (%s%s): %s" % (
            a["name"],
            a.get("kind", "http"),
            (" — JSON-RPC `%s`" % a["rpc_method"]) if a.get("kind") == "jsonrpc" else "",
            a.get("description", ""),
        )
        for a in spec.get("actions", [])
    ) or "- none"
    workflows_md = "\n".join(
        "- `%s`: %s (%d steps)" % (w["name"], w.get("description", ""), len(w.get("steps", [])))
        for w in spec.get("workflows", [])
    ) or "- none"
    first = (spec.get("actions", [{}]) or [{}])[0].get("name") or (spec.get("workflows", [{}]) or [{}])[0].get("name", "")
    auth = spec.get("auth_env_var", "")
    deps = spec.get("dependencies", [])
    return f"""# {spec['name']} (v2)

{spec['description']}

- Language: `python` (v2 multi-action)
- Default endpoint: `{spec.get('endpoint', '')}`
- Timeout: {spec.get('timeout_seconds', 30)}s, retries: {spec.get('max_retries', 3)}, max response: {spec.get('max_response_bytes', 1048576)} bytes
{f"- Auth: bearer token read from the `{auth}` environment variable (never embedded)." if auth else "- Auth: none."}
{f"- Dependencies (pinned): {', '.join(d['name'] + d['version'] for d in deps)} — see `{req_path}`." if deps else ""}

## Parameters

{params_md}

## Actions

{actions_md}

## Workflows

{workflows_md}

## Usage

```
python3 {tool_path} --input '{{"action": "{first}"}}'
```

Input may also be piped on stdin. Output is structured JSON:
`{{"ok": true, "tool": ..., "action": ..., "data": ...}}` or
`{{"ok": false, "error": {{"code": ..., "message": ...}}}}`.

Self-test (no network): `python3 {tool_path} --self-test`.
"""


def main():
    parser = argparse.ArgumentParser(description="Generate a functional tool from a JSON spec.")
    parser.add_argument("--spec", required=True, help="Path to the tool spec JSON")
    parser.add_argument("--output", required=True, help="Output directory for the tool and docs/")
    parser.add_argument("--registry", default=None, help="Registry JSON for resolving 'uses' (default: registry.json next to SKILL.md)")
    args = parser.parse_args()

    try:
        spec = load_spec(args.spec)
    except SpecError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    try:
        if is_v2(spec):
            out_path = generate_v2(spec, args.output, args.registry or default_registry_path())
            version = 2
        else:
            out_path = generate(spec, args.output)
            version = 1
    except SpecError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"ok": True, "tool": spec["name"], "language": spec["language"], "version": version, "path": os.path.abspath(out_path)}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
