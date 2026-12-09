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
| `endpoint` | http tools | URL the tool calls (use `127.0.0.1` fixtures in tests) |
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

## Output contract

Every generated tool prints one JSON object on stdout:

- success: `{"ok": true, "tool": ..., "status": ..., "data": ...}` (http) or
  `{"ok": true, "tool": ..., "returncode": ..., "stdout": ...}` (cli)
- failure: `{"ok": false, "error": {"code": ..., "message": ...}}` with a
  non-zero exit code (2 = input/validation, 1 = runtime failure, 3 = destructive refused)

## Safety invariants enforced by templates

- Secrets only from environment variables (`auth_env_var`); never literals.
- Bounded retries, per-attempt timeout, and a hard response-size cap.
- CLI tools refuse destructive command patterns unless the user explicitly
  passes `--allow-destructive` (requires prior explicit approval).
- `--self-test` runs offline validation checks without network access.
