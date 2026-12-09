# Multi-Step Workflows (v2)

A workflow is a named sequence of steps in a v2 spec. The generated tool runs
it when `action` is the workflow name. Each step runs one action of the same
tool, or one composed tool from `uses`.

```json
{
  "name": "city-then-chain",
  "description": "Look up a city, then get the chain id only when the city is Paris.",
  "steps": [
    {"name": "city", "action": "lookup", "input": {"city": "{input.city}"}},
    {"name": "chain", "action": "chain-id", "input": {},
     "condition": {"field": "input.city", "equals": "Paris"}}
  ]
}
```

## Step fields

| Field | Meaning |
| ----- | ------- |
| `name` | step name (lowercase-hyphen); used in `steps.<name>.data.<path>` references |
| `action` | action of this tool to run (exactly one of `action` / `tool`) |
| `tool` | composed tool name from `uses` to run |
| `input` | step input object; values may use placeholders (below) |
| `condition` | skip the step unless it holds (see below) |
| `on_error` | `"stop"` (default) or `"continue"` — what to do when the step fails |

## Placeholders

Step `input` values are strings with placeholders, resolved before the step
runs:

- `{input.<param>}` — a top-level input parameter, e.g. `{input.city}`.
- `{steps.<name>.data.<path>}` — a previous step's parsed output, e.g.
  `{steps.receipt.data.status}`.
- `{param}` — bare parameter name, resolved against the input dict.

A placeholder that cannot be resolved fails the step (and, with the default
`on_error: "stop"`, the workflow).

## Conditions (branching)

A step with a `condition` runs only when it holds; otherwise it is recorded
as `{"ok": true, "skipped": true, "data": null}` and the workflow continues.
Exactly one operator per condition:

- `{"field": "<path>", "equals": <value>}` — field equals the value.
- `{"field": "<path>", "not_equals": <value>}` — field differs (or is absent).
- `{"field": "<path>", "exists": true|false}` — field is present or absent.

Field paths use the same context as placeholders: `input.<param>` or
`steps.<name>.data.<path>`. Example: run a pending-transaction lookup only
when the receipt step returned null:

```json
{"name": "tx", "tool": "tx-by-hash",
 "condition": {"field": "steps.receipt.data", "equals": null},
 "input": {"tx-hash": "{input.tx-hash}"}}
```

## Output

A workflow run returns:

```json
{"workflow": "<name>", "ok": true,
 "steps": {"<step>": {"ok": true, "data": ...}, ...}}
```

On a step failure with `on_error: "stop"`, the workflow returns
`{"workflow": "<name>", "ok": false, "error": "step '<name>' failed: ...",
"steps": {...}}` with the completed steps included. With
`on_error: "continue"`, the failed step is recorded as
`{"ok": false, "error": "...", "data": null}` and later steps still run.

## Rules

- Steps run in order; a later step may reference any earlier step's output.
- Step names, action names, and tool names are validated at spec load time:
  unknown references are a spec error, not a runtime surprise.
- Workflows are plain data — no `eval`, no arbitrary code. The only
  executable content is `functions` (see [composition.md](composition.md)),
  which are audited separately.
- Composed tools run as subprocesses with the tool's timeout and a scrubbed
  environment; their failure is a step failure, never a crash.
