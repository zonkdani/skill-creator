---
name: tool-builder
description: >-
  Build production-ready tools, MCP servers, and integrations for Muse AI from
  natural language instructions. Generates functional Python, Bash, JavaScript,
  and CLI tools with JSON schemas, input validation, structured JSON output,
  bounded retries, timeouts, error handling, and resource limits. Version 2
  adds multi-action tools, multi-step workflows with conditions, JSON-RPC
  generation, pagination, batch requests, response parsing, pinned
  dependencies, composition, and regression testing. Converts API docs and
  OpenAPI specs into reusable tools, scaffolds MCP-compatible stdio servers,
  keeps a persistent versioned tool registry with backup and rollback,
  auto-generates tests and usage docs, audits generated code for secrets and
  unsafe patterns, and detects host runtimes. Use when the user asks to
  create, convert, package, test, audit, or update a tool, script, MCP
  server, RPC client, data-analysis helper, browser-automation helper, or
  authorized security-testing tool.
license: Apache-2.0
compatibility: >-
  Bundled scripts require Python 3.8+ (standard library only). Generated tools
  are stdlib-only unless a pinned, approved dependency is declared. The host
  agent must support reading files and executing local scripts. Generated HTTP
  tools require network access only at runtime, never at build time.
metadata:
  author: vibe-code
  version: "2.0.0"
---

# Tool Builder

Turns natural language instructions into functional, tested, audited tools and
MCP-compatible servers, and keeps a persistent registry of everything it builds.

## Safety rules (always apply)

1. **Never expose credentials.** Never read, print, log, store, or embed API
   keys, tokens, passwords, cookies, or private keys. Generated tools read
   secrets from environment variables or an approved secrets manager only.
2. **Approval gates.** Require explicit user approval before destructive
   commands, production/staging config changes, financial actions, or any
   security test against a target the user has not explicitly authorized in
   writing (scope file). Security-testing tools are generated only with a
   signed scope reference and are run against fixtures/mocks by default.
3. **Sandboxed testing first.** Always run generated tools against local
   fixtures and mock APIs (see `tests/fixtures/mock_api.py`) before any real
   endpoint. Use subprocess timeouts and resource limits.
4. **Audit before delivery.** Every generated tool must pass
   `scripts/audit_tool.py` (secrets, unsafe commands, unpinned dependencies)
   and the skill-creator's `audit_skill.py` when packaged.

## Workflow

### 1. Detect the host environment

Run `python3 scripts/check_env.py --json`. Record Python version and which of
bash, node, jq, zip are available. Only generate runtimes the host supports.
See [references/runtimes.md](references/runtimes.md).

### 2. Capture the tool spec

Convert the user's natural language into a JSON tool spec (schema:
[templates/tool_spec.schema.json](templates/tool_spec.schema.json), examples in
[assets/examples/](assets/examples/)). Fields: `name`, `language`
(`python|bash|javascript|cli`), `description`, `endpoint`, `method`,
`parameters` (name/type/required/description), `headers`, `auth_env_var`,
`timeout_seconds`, `max_retries`, `max_response_bytes`, `tests`.

**Version 2** (`"version": "2"`, python only) adds: `actions` (multi-action
tools; each action is one HTTP call or one JSON-RPC method with `rpc_method` /
`rpc_params`, `result_path` / `fields` response parsing, `pagination`,
`batch`, and `transform`), `workflows` (named multi-step workflows with
`condition` branching and `on_error` handling), `functions` (reusable
stdlib-only helpers used as action transforms), `uses` (compose other
registered tools in workflow steps), `dependencies` (exact-pinned versions
only), and `regression_tests` (cases run by `test_tool.py --regression`).
Version 1 specs (no `version` field) generate byte-identically to v1.
See [references/workflows.md](references/workflows.md),
[references/jsonrpc.md](references/jsonrpc.md),
[references/composition.md](references/composition.md).

### 3. Generate the tool

```
python3 scripts/generate_tool.py --spec my_spec.json --output tools/my_tool.py
```

Generates a functional tool from the matching template in `templates/` with:
JSON-schema input validation, structured JSON output, bounded retries with
backoff, timeouts, a response-size cap, and safe error reporting. For MCP
servers or OpenAPI conversions:

```
python3 scripts/make_mcp.py --spec my_spec.json --output tools/my_mcp_server.py
python3 scripts/make_mcp.py --from-openapi openapi.json --output tools/api_server.py
```

Details: [references/tool-spec.md](references/tool-spec.md),
[references/openapi-to-tools.md](references/openapi-to-tools.md),
[references/mcp-integration.md](references/mcp-integration.md).

### 4. Register the tool

```
python3 scripts/registry.py register tools/my_tool.py --spec my_spec.json
python3 scripts/registry.py list
python3 scripts/registry.py show my_tool
python3 scripts/registry.py verify
```

The registry (`registry.json` next to this SKILL.md, backups in
`registry-backups/`) tracks every generated tool with version history,
SHA-256 checksums, and spec snapshots. Updates bump the version and snapshot
the previous one; `rollback` restores any prior version, and `verify` checks
every registered file against its recorded hash (use it after an upgrade to
prove existing tools are untouched). See
[references/registry.md](references/registry.md).

### 5. Test the tool

```
python3 scripts/test_tool.py tools/my_tool.py --mock
python3 scripts/test_tool.py tools/my_tool.py --integration --endpoint http://127.0.0.1:8765
python3 scripts/test_tool.py tools/my_tool.py --regression --spec my_spec.json
```

Runs unit checks (help output, schema validation of bad input, self-test) and
integration checks against the loopback mock API with a subprocess timeout and
a scrubbed environment (credential-like env vars removed). For v2 specs,
`--regression` runs the spec's `regression_tests` cases and compares
structured output (ok / data_path / equals / min / exists / error_code) —
run it before and after every update so a new version cannot silently break
an old behavior. Debug failures by re-running with `--verbose`. See
[references/testing.md](references/testing.md).

### 6. Audit the tool

```
python3 scripts/audit_tool.py tools/my_tool.py
python3 scripts/audit_tool.py --spec my_spec.json
```

Scans for leaked secrets, unsafe commands, unpinned dependencies, and missing
approval gates. The `--spec` mode audits a v2 spec's dependency pins,
reusable functions, and workflow references. Resolve all critical/high
findings before delivery. Checklist:
[references/security-audit.md](references/security-audit.md).

### 7. Document and deliver

Generate usage docs from the spec (the generator writes a `--help` epilog and
`docs/` example automatically; see [references/documentation.md](references/documentation.md)),
re-run validation with the skill-creator's `validate_skill.py` /
`audit_skill.py` when packaging the skill itself, and package with
`package_skill.py`.

## Integrations

When the sibling skills are installed, reuse them instead of re-implementing:
`skill-creator` (validate/audit/package skills), `self-healing` (diagnose and
repair failing generated tools), `captcha-handler` (pause browser automation
on CAPTCHAs), `bug-bounty-researcher` (scope-guarded authorized security
testing). See [references/skill-integration.md](references/skill-integration.md).

## Bundled resources

- `scripts/check_env.py` — host runtime/capability detection (python, bash,
  node, npm, pip, jq, zip, git, docker).
- `scripts/generate_tool.py` — generate a functional tool from a JSON spec
  (v1 single-request, v2 multi-action).
- `scripts/make_mcp.py` — scaffold an MCP-compatible stdio server from specs or OpenAPI
  (v2 specs expose one MCP tool per action/workflow).
- `scripts/registry.py` — persistent versioned tool registry with backup/rollback/verify.
- `scripts/test_tool.py` — sandboxed unit + integration + regression testing with mock APIs.
- `scripts/audit_tool.py` — security audit of generated code, dependencies, and v2 specs.
- `templates/` — tool templates (python, bash, javascript, cli, multi-action v2),
  MCP server template, tool spec schema.
- `assets/examples/` — example tool specs (v1 and v2).
- `references/` — detailed guides loaded on demand.
- `tests/` — test suite for this skill itself, with loopback mock API and mock JSON-RPC fixtures.
- `INSTALL.md` — installation instructions.
