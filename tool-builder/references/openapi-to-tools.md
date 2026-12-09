# Converting OpenAPI Specifications into Tools

`scripts/make_mcp.py --from-openapi openapi.json --output server.py` converts
an OpenAPI 3.x document into one tool spec per operation, then scaffolds an
MCP-compatible stdio server exposing all of them.

## Mapping

- Each `paths.<path>.<method>` operation becomes a tool named after its
  `operationId` (sanitized to lowercase-hyphen), or
  `<api>_<method>_<path>` when absent.
- `parameters` (query/path/header) and the `application/json` request-body
  schema become the tool's `parameters` with types and required flags.
- `servers[0].url + path` becomes the tool `endpoint`; method is preserved.
- Timeouts default to 30s, retries 3, response cap 1 MiB — override by editing
  the generated specs and re-running `generate_tool.py`.

## Workflow

1. Save the API's OpenAPI JSON locally (from official docs or the provider's
   `/.well-known/openapi.json`); never fetch it at generation time from an
   untrusted source.
2. Inspect the generated server with `tools/list` over stdio.
3. Point test endpoints at the loopback mock API (`tests/fixtures/mock_api.py`)
   before touching the real API.
4. Audit with `scripts/audit_tool.py`; register with `scripts/registry.py`.

## Limitations

- Only `application/json` request bodies are converted; other content types
  become a single `body` string parameter in future versions.
- Auth schemes are not auto-wired; set `auth_env_var` per tool after
  generation. Never paste tokens from the spec into code.
