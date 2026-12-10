---
name: dynamic-tool-selection
description: >-
  Intelligently coordinate all installed skills, scripts, CLI tools, and MCP
  integrations for Muse AI. Use when a task could be handled by more than one
  tool or skill, when you need automatic tool discovery and ranking, when
  chaining multiple skills into a workflow, when a tool fails and a fallback
  is needed, or when you want reliable, permission-aware, checkpointed
  execution with persistent metrics. Discovers capabilities, classifies tasks,
  ranks tools by capability, reliability, latency, and cost, plans sequential
  and parallel workflows, detects circular dependencies and infinite loops,
  validates results (including false successes), and never bypasses security
  policies or approval gates through alternative tools.
license: Apache-2.0
compatibility: >-
  Bundled engine requires Python 3.8+ (standard library only). The host agent
  must support reading files and executing local scripts. No network access
  is required by the engine itself; it only inspects capabilities that already
  exist on the host.
metadata:
  author: vibe-code
  version: "1.0.0"
---

# Dynamic Tool Selection

A routing and workflow engine that makes the agent pick the right tool every
time instead of guessing. It inspects the real host, builds a capability
registry, classifies the task, ranks candidates, plans a workflow, executes it
with checkpoints and fallbacks, and learns from every run.

## Quickstart

```bash
cd dynamic-tool-selection
python3 scripts/dts.py discover                 # build the capability registry
python3 scripts/dts.py classify "fix the flaky web scraper"
python3 scripts/dts.py select "audit this repo for vulnerabilities" --budget 5000
python3 scripts/dts.py plan "research bug bounty scope then write a report" --json
python3 scripts/dts.py run --workflow assets/examples/workflow.example.json
python3 scripts/dts.py metrics
```

State (registry, metrics, logs, checkpoints) lives in `~/.muse/dynamic-tool-selection/`
or the `state_dir` set in `assets/config/dts.config.example.json`.

## How it works

1. **Discovery** (`scripts/discovery.py`) scans skill directories with
   `SKILL.md`, allowlisted executables on `PATH`, and MCP config files that
   actually exist. Run `discover --refresh` to pick up newly installed skills.
2. **Classification** (`scripts/classify.py`) maps the task text to capability
   categories (research, web, network, code, git, data, skill-mgmt, ...).
3. **Ranking** (`scripts/select.py`) scores every candidate by capability
   match, persisted reliability, average latency, and token cost. Denied tools
   and over-budget tools are excluded before ranking.
4. **Planning** (`scripts/plan.py`) builds a DAG from a workflow JSON or auto
   plans from a task; cycles raise `PlanError`; independent steps form
   parallel levels.
5. **Execution** (`scripts/execute.py`) runs levels with a thread pool,
   enforces the security policy on every step, validates outputs (exit code,
   expectations, false-success markers), falls back to the next allowed tool
   on recoverable failure, writes a checkpoint after every step (resume with
   `--resume`), and appends structured JSONL logs. A global step cap plus a
   visited (tool, args) set prevent infinite loops.
6. **Metrics** (`scripts/metrics.py`) persist per-tool reliability/latency
   and workflow history; these feed back into ranking on the next run.

## Security rules (hard constraints)

- Denied tools are never executed and never appear as fallbacks — alternative
  tools cannot be used to bypass a denial.
- Approval-gated actions fail closed with `ApprovalRequired` unless the run
  is started with explicit `--approve`.
- Secrets are never read, printed, logged, or embedded. The executor never
  echoes environment variables or credential material into logs.
- Only `cli` and `script` capabilities are executed locally. `skill` and
  `mcp` steps are emitted as deferred instructions for the host — the engine
  does not pretend to run what it cannot run.

## Workflow format

See [references/workflow-format.md](references/workflow-format.md) and
[assets/examples/workflow.example.json](assets/examples/workflow.example.json).
Each step has `id`, `tool` (registry id) or `command`, optional `depends_on`,
`args`, `expect` (min_bytes / contains / not_contains / json / nonempty),
`fallback`, `auto_fallback`, `max_attempts`, and `timeout`.

## Resources

- `references/architecture.md` — engine design and data flow
- `references/capability-model.md` — registry schema and capability fields
- `references/security-model.md` — policy enforcement and approval gates
- `references/skill-integration.md` — chaining skill-creator, tool-builder, self-healing, captcha-handler, bug-bounty-researcher, network-diagnostics, web-reliability
- `assets/schemas/` — JSON schemas for the registry and workflows
- `assets/config/` — config and policy templates
- `tests/` — comprehensive test suite: `python3 tests/run_tests.py`
