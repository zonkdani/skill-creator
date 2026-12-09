#!/usr/bin/env python3
"""Generate a functional tool (python/bash/javascript/cli) from a JSON tool spec."""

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


def main():
    parser = argparse.ArgumentParser(description="Generate a functional tool from a JSON spec.")
    parser.add_argument("--spec", required=True, help="Path to the tool spec JSON")
    parser.add_argument("--output", required=True, help="Output directory for the tool and docs/")
    args = parser.parse_args()

    try:
        spec = load_spec(args.spec)
    except SpecError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    out_path = generate(spec, args.output)
    print(json.dumps({"ok": True, "tool": spec["name"], "language": spec["language"], "path": os.path.abspath(out_path)}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
