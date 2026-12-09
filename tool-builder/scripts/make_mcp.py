#!/usr/bin/env python3
"""Scaffold an MCP-compatible stdio server from tool specs or an OpenAPI document."""

import argparse
import json
import os
import re
import stat
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tool_spec import SpecError, load_spec, validate_spec  # noqa: E402
from generate_tool import TEMPLATE_DIR, py_literal, render  # noqa: E402


def openapi_to_specs(openapi, base_name="api"):
    """Convert an OpenAPI 3.x document into tool specs (one per operation)."""
    if not isinstance(openapi, dict) or "paths" not in openapi:
        raise SpecError("OpenAPI document must be an object with 'paths'")
    info = openapi.get("info", {})
    servers = openapi.get("servers") or [{"url": ""}]
    base_url = servers[0].get("url", "").rstrip("/")
    specs = []
    for path, item in openapi.get("paths", {}).items():
        if not isinstance(item, dict):
            continue
        for method, op in item.items():
            if method.lower() not in ("get", "post", "put", "patch", "delete") or not isinstance(op, dict):
                continue
            op_id = op.get("operationId") or (base_name + "_" + method.lower() + "_" + path.strip("/").replace("/", "_"))
            name = re.sub(r"(?<!^)(?=[A-Z])", "_", str(op_id)).lower()
            name = re.sub(r"[^a-z0-9]+", "-", name).strip("-") or base_name
            name = re.sub(r"-{2,}", "-", name)
            params = []
            for prm in op.get("parameters", []) or []:
                ptype = {"query": "string", "path": "string", "header": "string"}.get(prm.get("in"), "string")
                schema = prm.get("schema", {})
                ptype = schema.get("type", ptype)
                if ptype == "integer" or ptype == "number" or ptype == "boolean":
                    pass
                params.append({
                    "name": str(prm.get("name", "param")).lower().replace("-", "_"),
                    "type": ptype if ptype in ("string", "integer", "number", "boolean") else "string",
                    "required": bool(prm.get("required")),
                    "description": prm.get("description", ""),
                })
            body = (op.get("requestBody") or {}).get("content", {}).get("application/json", {}).get("schema", {})
            props = (body or {}).get("properties", {})
            for pname, pschema in props.items():
                params.append({
                    "name": str(pname).lower().replace("-", "_"),
                    "type": pschema.get("type", "string") if pschema.get("type") in ("string", "integer", "number", "boolean", "object", "array") else "string",
                    "required": pname in ((body or {}).get("required", [])),
                    "description": pschema.get("description", ""),
                })
            spec = {
                "name": name[:64],
                "language": "python",
                "description": (op.get("summary") or op.get("description") or f"{method.upper()} {path}")[:1024],
                "endpoint": base_url + path,
                "method": method.upper(),
                "parameters": params,
                "timeout_seconds": 30,
                "max_retries": 3,
                "max_response_bytes": 1048576,
                "tags": ["openapi", info.get("title", base_name)],
            }
            validate_spec(spec, source=f"openapi operation {op_id}")
            specs.append(spec)
    if not specs:
        raise SpecError("no operations found in OpenAPI document")
    return specs


def build_server(server_name, tool_entries, output_path):
    template_path = os.path.join(TEMPLATE_DIR, "mcp_server.py.tmpl")
    with open(template_path, encoding="utf-8") as fh:
        text = fh.read()
    text = text.replace("__SERVER_NAME__", server_name)
    text = text.replace("__SERVER_VERSION__", "1.0.0")
    text = text.replace("__TOOLS_JSON__", py_literal(tool_entries))
    with open(output_path, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.chmod(output_path, os.stat(output_path).st_mode | stat.S_IXUSR)
    return output_path


def main():
    parser = argparse.ArgumentParser(description="Scaffold an MCP-compatible stdio server.")
    parser.add_argument("--spec", action="append", default=[], help="Tool spec JSON (repeatable)")
    parser.add_argument("--from-openapi", help="OpenAPI 3.x JSON document to convert into tools")
    parser.add_argument("--tools-dir", help="Directory containing generated tool files to expose")
    parser.add_argument("--name", default="muse-tools", help="Server name")
    parser.add_argument("--output", required=True, help="Output path for the MCP server script")
    args = parser.parse_args()

    specs = []
    for path in args.spec:
        try:
            specs.append(load_spec(path))
        except SpecError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
    if args.from_openapi:
        try:
            with open(args.from_openapi, encoding="utf-8") as fh:
                openapi = json.load(fh)
            specs.extend(openapi_to_specs(openapi, base_name=args.name))
        except (OSError, json.JSONDecodeError, SpecError) as exc:
            print(f"error: cannot convert OpenAPI: {exc}", file=sys.stderr)
            return 2
    if not specs and not args.tools_dir:
        print("error: provide --spec, --from-openapi, or --tools-dir", file=sys.stderr)
        return 2

    entries = []
    for spec in specs:
        tool_path = os.path.abspath(os.path.join(args.tools_dir or ".", spec["name"] + ".py"))
        base = {
            "description": spec["description"],
            "path": tool_path,
            "auth_env_var": spec.get("auth_env_var", ""),
            "timeout_seconds": int(spec.get("timeout_seconds", 30)),
        }
        actions = spec.get("actions", []) or []
        workflows = spec.get("workflows", []) or []
        if str(spec.get("version", "1")) == "2" and (actions or workflows):
            # v2: expose each action and workflow as its own MCP tool; the
            # server injects the action name when it calls the generated tool.
            top_params = list(spec.get("parameters", []))
            for action in actions:
                params = list(top_params) + list(action.get("parameters", []))
                entries.append(dict(base, name="%s-%s" % (spec["name"], action["name"]),
                                    description=action.get("description") or spec["description"],
                                    parameters=params, action=action["name"]))
            for flow in workflows:
                entries.append(dict(base, name="%s-%s" % (spec["name"], flow["name"]),
                                    description=flow.get("description") or spec["description"],
                                    parameters=list(top_params), action=flow["name"]))
        else:
            entries.append(dict(base, name=spec["name"], parameters=spec.get("parameters", [])))
    if args.tools_dir:
        for fname in sorted(os.listdir(args.tools_dir)):
            if fname.endswith((".py", ".sh")) and fname not in {os.path.basename(e["path"]) for e in entries}:
                entries.append({
                    "name": os.path.splitext(fname)[0],
                    "description": f"Tool {fname} from {args.tools_dir}",
                    "parameters": [],
                    "path": os.path.abspath(os.path.join(args.tools_dir, fname)),
                    "auth_env_var": "",
                    "timeout_seconds": 30,
                })

    out = build_server(args.name, entries, args.output)
    print(json.dumps({"ok": True, "server": args.name, "tools": [e["name"] for e in entries],
                      "path": os.path.abspath(out)}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
