# Tool Composition and Reusable Functions (v2)

V2 tools compose in two ways: shared helper functions inside one tool, and
calling other registered tools from a workflow.

## Reusable functions

`functions` maps a name to a `def <name>(...)` block. The generator emits the
block into the tool, and an action may name it as its `transform` — applied
to the parsed result (per item for lists).

```json
{
  "functions": {
    "chain_id_info": "def chain_id_info(v):\n    return {\"chain_id\": int(v, 16), \"chain_id_hex\": v}"
  },
  "actions": [
    {"name": "chain-id", "kind": "jsonrpc", "rpc_method": "eth_chainId",
     "rpc_params": [], "transform": "chain_id_info"}
  ]
}
```

Rules:

- Function names are valid Python identifiers (lowercase, underscores).
- stdlib-only, no I/O: the validator rejects `import os/sys/subprocess/
  socket`, `eval`, `exec`, `open`, `__import__`, and `os.`/`sys.`/
  `subprocess.` attribute access. `audit_tool.py --spec` checks the same.
- A `transform` must name a declared function (spec error otherwise).
- The tool's `--self-test` compiles the functions block offline.
- Functions are pure data transformations: they receive the parsed result
  and return the value that becomes the action's `data`. They cannot make
  network calls or read files.

## Composing other tools (`uses`)

A spec may list other registered tools in `uses`; workflow steps may then
call them with `"tool"` instead of `"action"`:

```json
{
  "uses": [{"tool": "weather-lookup"}],
  "workflows": [
    {"name": "report", "steps": [
      {"name": "weather", "tool": "weather-lookup", "input": {"city": "{input.city}"}},
      {"name": "chain", "action": "chain-id", "input": {}}
    ]}
  ]
}
```

- At generation time, `generate_tool.py` resolves each `uses` entry against
  the registry (`--registry`, default `registry.json` next to SKILL.md).
  An unregistered tool is a generation error — composition never silently
  points at a missing file.
- At runtime, the composed tool runs as a subprocess
  (`sys.executable <path> --input <json>`) with the tool's timeout; its
  stdout must be the structured JSON contract. A non-JSON reply or
  `{"ok": false}` is a step failure.
- The composed tool's path is baked into the generated tool at build time;
  re-generate after the composed tool moves or is re-registered.
- `uses` entries may carry an `"as"` alias; workflow steps may use the alias
  or the registered name.

## MCP exposure

`make_mcp.py` exposes each v2 action and workflow as its own MCP tool
(`<tool>-<action>`), with the action's parameters merged into the input
schema; the server injects the action name when it calls the generated tool.
A composed tool is exposed through its own MCP entry, not inlined.

## Dependency management

`dependencies` declares third-party packages the generated tool needs. Every
entry must be an exact pin (`{"name": "requests", "version": "==2.32.3"}`).
Unpinned versions are a spec validation error and an audit finding
(`audit_tool.py --spec`). The generator writes a pinned
`requirements-<tool>.txt` next to the tool; installing it is the user's
explicit step — generation never runs pip.
