# Testing Generated Tools

`scripts/test_tool.py <tool> --mock` runs everything against a loopback mock
API (`tests/fixtures/mock_api.py`, bound to 127.0.0.1 only).

## Layers

1. **Unit (always, offline):** the tool's `--self-test`, rejection of unknown
   fields, rejection of malformed JSON, rejection of empty input. Each check
   is a subprocess with a hard timeout, a fresh temp cwd, and a scrubbed
   environment (any env var whose name contains KEY/TOKEN/SECRET/PASSWORD/
   CREDENTIAL/PRIVATE is removed, so tests can never leak real secrets).
2. **Integration (`--mock`):** happy-path call against the mock API, structured
   JSON output check (`ok`/`data` shape), and an error-path call (unknown
   subject returns a structured error, not a traceback).
3. **Regression (`--regression --spec <spec.json>`, v2):** runs the spec's
   `regression_tests` cases against the tool and compares structured output.
   Each case is `{name, input, expect}` where `expect` has `ok` (bool) and
   optionally `data_path` (dot-path into the output) with `equals` (exact),
   `min` (numeric lower bound), or `exists` (bool), plus `error_code` for
   failure cases. Run regression before and after every update: a new version
   that breaks an old case fails the suite. Regression cases may target a
   live endpoint — that is the spec author's explicit choice; prefer the
   loopback fixtures (`tests/fixtures/mock_api.py`, `tests/fixtures/mock_rpc.py`)
   whenever the behavior can be checked locally.

## Debugging

- Re-run with `--verbose` to see raw tool output per check.
- Point at a different fixture with `--endpoint http://127.0.0.1:<port>/...`
  (the runner rewrites a temp copy of the tool; the original is untouched).
- Set `TOOL_BUILDER_TEST_INPUT` to change the integration input JSON.
- The skill's own suite: `python3 tests/run_tests.py` (unittest discovery;
  loopback only).

## Boundaries

Tests never touch external hosts. Any real-endpoint run is the user's explicit
choice and must go through `audit_tool.py` first.
