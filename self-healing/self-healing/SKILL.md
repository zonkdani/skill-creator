---
name: self-healing
description: >-
  Detect, diagnose, and repair errors in scripts, configurations, dependencies,
  and tool workflows for Muse AI. Use when a task fails with an API, network,
  timeout, rate-limit, dependency, or configuration error, or when the agent
  needs bounded retries with exponential backoff, task checkpointing, safe
  rollback and backup, alternative execution strategies, post-repair
  validation, or a persistent memory of previous errors and proven fixes.
  Never bypasses security restrictions and never performs destructive
  operations without explicit user approval.
license: Apache-2.0
compatibility: >-
  Bundled scripts require Python 3.8+ (standard library only). No network
  access is required by the scripts; they only touch local files and the
  commands the user explicitly provides.
metadata:
  author: vibe-code
  version: "1.0.0"
---

# Self-Healing

Gives the agent a disciplined loop for recovering from failures: detect the
error, classify it, find the root cause, consult what already worked, apply a
safe repair or alternative strategy, validate the fix, and remember the
outcome. All state (checkpoints, knowledge base, reports) lives in a local
`.self-healing/` directory and is never sent anywhere.

## Hard rules (never break these)

1. Never bypass security restrictions, modify permissions, or expose
   credentials. Secrets are never read, printed, logged, or stored.
2. Never run destructive operations (deleting user files, force-pushing,
   dropping data, privilege escalation) without explicit user approval.
   Repairs are backups-first: checkpoint before touching anything, and keep
   a rollback path at all times.
3. Never modify other installed skills without authorization.
4. Never retry forever: every retry loop is bounded (max attempts, max total
   time, exponential backoff with jitter) and stops early when the same
   failure repeats, to prevent infinite loops.
5. Prefer the least invasive strategy first: retry, then alternative
   execution, then repair; validate after every change.

## Workflow

### 1. Detect and classify the error

Run `scripts/diagnose.py --text "<error output>" --json`. It returns a
category (`api_error`, `network_error`, `timeout`, `rate_limit`,
`dependency_error`, `config_error`, `script_error`, `permission_error`,
`unknown`), matched signatures, root-cause hypotheses, whether the error is
retryable, and a stable signature for the knowledge base. See
[the error taxonomy](references/error-taxonomy.md).

### 2. Check the environment

Run `scripts/env_detect.py --skills-root <skills-dir> --json` to detect the
Python version, platform, available tools, writable workspace, installed
skills (and name conflicts with `self-healing`), and which required
environment variables are set (names only, never values). The scripts never
make network calls on their own. See
[skill compatibility](references/skill-compatibility.md).

### 3. Consult persistent knowledge

Run `scripts/knowledge.py lookup --signature "<signature>" --json` before
deciding on a fix. Previously successful solutions are ranked by success
rate. Record every outcome with `scripts/knowledge.py record ...`.
Format: [knowledge base reference](references/knowledge-base.md).

### 4. Checkpoint before any mutation

Run `scripts/checkpoint.py create --files <paths...> --label "<why>"` to
back up files (content + SHA-256 manifest) into the state directory.
`rollback --checkpoint <id>` restores them, keeping a pre-rollback backup of
the current state. Nothing is ever deleted.

### 5. Execute with bounded retries

Run `scripts/retry.py --max-attempts 5 -- cmd args...` or wrap the failing
operation with `run_with_retry()` in your own code. Exponential backoff with
jitter, a total-time budget, and loop prevention (abort when the identical
failure signature repeats) are built in.

### 6. Choose a repair strategy

`scripts/heal.py plan --text "<error>" --json` prints an ordered strategy
list per category with the approval level each step needs. Full detail:
[repair strategies](references/repair-strategies.md). Strategy order is
always: retry with backoff, then alternative execution, then repair
config/script, then dependency recovery (requires approval), then rollback.
Safety gates: [the safety rules](references/safety-rules.md).

### 7. Run the full healing pipeline

```
python3 scripts/heal.py run --cmd "<command>" \
  --files <files-that-may-change...> \
  [--validate-cmd "<check>"]... [--max-attempts 5] [--state-dir .self-healing]
```

This checkpoints the files, runs the command with bounded retries, diagnoses
any failure, looks up proven solutions in the knowledge base, validates the
result, records the outcome, and writes a JSON report to
`<state-dir>/last-report.json`. Without `--apply`, it only diagnoses and
reports — it never mutates anything outside the state directory.

### 8. Validate and regression-test after repair

Run `scripts/validate_repair.py --target-cmd "<command>" --check "<cmd>" ...`
to re-run the repaired target plus regression checks and get a pass/fail
JSON report. Re-run the whole flow after every change; never assume a fix
worked.

### 9. Roll back if the repair made things worse

```
python3 scripts/heal.py rollback --checkpoint <id> [--state-dir .self-healing]
python3 scripts/checkpoint.py list
```

## Token discipline

Keep this file small on purpose. Load only the reference you need for the
current error category; do not read all of `references/` at once.

## Bundled resources

- `scripts/diagnose.py` — error classification, root-cause hypotheses, signatures.
- `scripts/env_detect.py` — environment, tool, and installed-skill detection.
- `scripts/knowledge.py` — persistent memory of errors and proven solutions.
- `scripts/checkpoint.py` — backup, checkpoint, verify, rollback.
- `scripts/retry.py` — bounded retries, exponential backoff, loop prevention.
- `scripts/validate_repair.py` — post-repair validation and regression checks.
- `scripts/heal.py` — end-to-end pipeline orchestrator (diagnose/plan/run/rollback).
- `references/` — taxonomy, strategies, safety rules, knowledge format, compatibility.
- `assets/templates/` — JSON examples for checkpoints, knowledge entries, reports.
- `tests/` — unit tests: `python3 -m unittest discover -s tests -v` from this directory.
