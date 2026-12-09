# Tool Spec Reference

A tool spec is a JSON document (schema: [../templates/tool_spec.schema.json](../templates/tool_spec.schema.json))
that fully describes a tool. `scripts/generate_tool.py` renders it into a
functional tool; `scripts/make_mcp.py` exposes it through an MCP-compatible
server; `scripts/registry.py` records it.

## Fields

| Field | Required | Meaning |
| ----- | -------- | ------- |
| `name` | yes | lowercase-hyphen name; becomes file stem and registry key |
| `language` | yes | `python`, `bash`, `javascript`, or `cli` |
| `description` | yes | what the tool does; also used in generated docs |
| `version` | no | `"1"` (default) or `"2"` — see below |
| `endpoint` | http tools | URL the tool calls (use `127.0.0.1` fixtures in tests); v2 default endpoint for actions without their own |
| `method` | no | HTTP method, default `GET` |
| `command` | cli tools | argv template with `{param}` placeholders |
| `parameters` | no | list of `{name, type, required, description, default}` |
| `headers` | no | static headers (never credentials) |
| `auth_env_var` | no | uppercase env var name holding a bearer token |
| `timeout_seconds` | no | per-attempt timeout, 1-600 (default 30) |
| `max_retries` | no | bounded retries with exponential backoff, 0-10 (default 3) |
| `max_response_bytes` | no | response size cap, 1 KiB-100 MiB (default 1 MiB) |
| `allow_destructive` | no | cli tools: whether destructive patterns need `--allow-destructive` |
| `tags` | no | free-form labels for registry filtering |

## Version 2 fields (python only)

A spec with `"version": "2"` (or with `actions`/`workflows`) generates a
multi-action tool from `templates/tool_multi_action.py.tmpl`. Input always
includes `action` (the action or workflow name). All v2 fields are optional;
a v2 spec without them behaves like v1.

| Field | Meaning |
| ----- | ------- |
| `actions` | list of `{name, kind ("http"\|"jsonrpc"), description, endpoint, method, rpc_method, rpc_params, parameters, requires, result_path, fields, pagination, batch, transform}` |
| `workflows` | list of `{name, description, steps}` — see [workflows.md](workflows.md) |
| `functions` | `{name: "def name(...): ..."}` reusable stdlib-only helpers, used as action `transform`s — see [composition.md](composition.md) |
| `uses` | list of `{tool, as}` — other registered tools composed in workflow steps |
| `dependencies` | list of `{name, version}` — versions must be exact pins (`==x.y.z`); unpinned is a validation error |
| `regression_tests` | list of `{name, input, expect}` — see [testing.md](testing.md) |

Action details:

- `kind: "jsonrpc"` builds a JSON-RPC 2.0 envelope (`rpc_method`,
  `rpc_params` with `{param}` placeholders) and unwraps `result`.
  See [jsonrpc.md](jsonrpc.md).
- `result_path` is a dot-path into the response (`data.items`, `result[0].id`)
  extracted automatically; `fields` reshapes the extracted object
  (`{out_name: dot-path}`).
- `pagination: {type ("offset"\|"cursor"\|"page"), param, result_path, next_path, max_pages, page_size}` loops pages and returns `{items, pages, count}`.
- `batch: {enabled: true, max_items}` sends the `items` array as one JSON-RPC
  batch (or repeated HTTP calls) and returns `{items, count}`.
- `transform` names a function from `functions`, applied to the parsed result
  (per item for lists).

## Output contract

Every generated tool prints one JSON object on stdout:

- success: `{"ok": true, "tool": ..., "status": ..., "data": ...}` (http) or
  `{"ok": true, "tool": ..., "returncode": ..., "stdout": ...}` (cli)
- v2 success: `{"ok": true, "tool": ..., "action": ..., "data": ...}`
- failure: `{"ok": false, "error": {"code": ..., "message": ...}}` with a
  non-zero exit code (2 = input/validation, 1 = runtime failure, 3 = destructive refused)

## Safety invariants enforced by templates

- Secrets only from environment variables (`auth_env_var`); never literals.
- Bounded retries, per-attempt timeout, and a hard response-size cap.
- CLI tools refuse destructive command patterns unless the user explicitly
  passes `--allow-destructive` (requires prior explicit approval).
- `--self-test` runs offline validation checks without network access.
