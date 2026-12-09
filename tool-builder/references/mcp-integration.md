# MCP-Compatible Server Integration

`scripts/make_mcp.py` scaffolds a stdio JSON-RPC 2.0 server (MCP-compatible
`initialize` / `tools/list` / `tools/call`) that wraps generated tools.

## Protocol surface

Send one JSON-RPC message per line on stdin; receive one response per line on
stdout:

```
{"jsonrpc": "2.0", "id": 1, "method": "initialize"}
{"jsonrpc": "2.0", "id": 2, "method": "tools/list"}
{"jsonrpc": "2.0", "id": 3, "method": "tools/call",
 "params": {"name": "weather-lookup", "arguments": {"city": "Paris"}}}
```

- `initialize` returns `protocolVersion`, `serverInfo`, and `capabilities.tools`.
- `tools/list` returns each tool's `name`, `description`, and JSON
  `inputSchema` derived from the spec parameters.
- `tools/call` validates `arguments` against the schema (unknown fields and
  missing required fields are rejected with `isError: true`), then executes
  the tool as a subprocess with a timeout and returns its structured JSON as
  text content.

## Safety

- The server passes only the ambient environment to tools; if a tool declares
  `auth_env_var` and it is unset, the call fails fast instead of sending an
  unauthenticated request.
- Tool subprocesses run with the tool's own timeout (`timeout_seconds`).
- The server itself is stdlib-only and reads/writes only stdin/stdout.
