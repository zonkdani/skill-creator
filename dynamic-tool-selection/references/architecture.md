# Architecture

## Data flow

```
task text
   │
   ▼
classify.py ──► categories ──┐
   │                          ▼
discovery.py ──► registry ──► select.py ──► ranked tools (+ fallbacks)
   │                          │                    │
   ▼                          ▼                    ▼
metrics.json ◄────────── plan.py ──► workflow ──► execute.py ──► report + checkpoints + logs
   └──────────────────────────────┘                    (feeds metrics)
```

## Components

| Module | Responsibility |
| --- | --- |
| `scripts/discovery.py` | Scan skills dirs, PATH allowlist, MCP configs; `refresh_new_skills` detects newly installed skills |
| `scripts/registry.py` | Capability registry: validate, load/save (atomic), upsert, query |
| `scripts/classify.py` | Keyword/phrase taxonomy → ordered categories for a task |
| `scripts/select.py` | Weighted ranking (capability, reliability, latency, cost); policy + budget filters; fallback selection |
| `scripts/plan.py` | Workflow validation, cycle detection (DFS), topological levels (Kahn), auto-planning |
| `scripts/execute.py` | Level-parallel execution, permission checks, subprocess runners, checkpoint/resume, JSONL logs, loop prevention |
| `scripts/validate.py` | Exit-code + expectation checks + false-success marker detection |
| `scripts/metrics.py` | Persistent per-tool metrics and workflow history (JSON) |
| `scripts/permissions.py` | Policy loading and enforcement; deny + approval gates, fail closed |
| `scripts/dts.py` | CLI tying it all together |

## State layout

```
<state_dir>/
├── registry.json            # capability registry (schema: assets/schemas/registry.schema.json)
├── metrics.json             # per-tool metrics + workflow history
├── logs/<run_id>.jsonl      # structured execution logs
└── checkpoints/<run_id>.json # completed step results for --resume
```

## Execution model

- Workflow steps form a DAG. `topo_levels` groups steps into levels; steps in
  the same level run in parallel via `ThreadPoolExecutor` (bounded by
  `policy.max_parallel`), levels run sequentially.
- Only `cli:` and `script:` capabilities are executed locally. `skill:` and
  `mcp:` steps are returned with status `deferred` plus an instruction payload
  for the host agent — the engine never fabricates their results.
- After every step the executor appends a JSONL log line and rewrites the
  checkpoint atomically (`os.replace`), so a crashed run can resume with
  `--resume` without repeating completed steps.
- Loop prevention is three-layered: per-step `max_attempts`, a visited set of
  (tool, args-hash) pairs, and a global executed-step cap (64).
