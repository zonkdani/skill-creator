# Workflow format

A workflow is a JSON document validated by `scripts/plan.py` and executed by
`scripts/execute.py`. Schema: `assets/schemas/workflow.schema.json`.

```json
{
  "name": "example",
  "steps": [
    {
      "id": "fetch",
      "tool": "cli:curl",
      "args": ["-s", "https://example.com"],
      "expect": {"nonempty": true, "min_bytes": 10},
      "timeout": 15,
      "max_attempts": 3,
      "fallback": ["cli:python3"],
      "auto_fallback": true,
      "depends_on": []
    }
  ]
}
```

## Step fields

| Field | Type | Meaning |
| --- | --- | --- |
| `id` | string, required, unique | Step identifier; used in checkpoints and logs |
| `tool` | string | Registry capability id (`cli:git`, `skill:web-reliability`, ...) |
| `command` | array | Ad-hoc command used when `tool` is absent |
| `args` | array | Arguments appended to the tool/command |
| `depends_on` | array of ids | Creates DAG edges; unknown ids and cycles are rejected |
| `expect` | object | `min_bytes`, `contains`, `not_contains`, `json`, `nonempty` |
| `fallback` | array of tool ids | Tried in order after a recoverable failure |
| `auto_fallback` | bool | Pick the next ranked allowed tool for the step's task |
| `max_attempts` | int | Per-step retry cap (default 3) |
| `timeout` | seconds | Per-attempt subprocess timeout (default 30) |

## Semantics

- Steps with no dependencies between them share a topological level and run
  in parallel (bounded by `policy.max_parallel`).
- A step whose dependency failed is `skipped`.
- `skill:`/`mcp:` steps return status `deferred` with an `instruction`
  payload — the host agent executes them.
- Every step result is checkpointed; rerun with `--resume` to continue.
- Run status: `success` (all steps success/deferred), `partial` (some
  failed), `failed` (all failed). Denied/approval-required steps fail closed.
