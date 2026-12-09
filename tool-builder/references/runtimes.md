# Host Runtime Detection

Run `scripts/check_env.py --json` before generating tools. It reports the
Python version and probes for `bash`, `node`, `npm`, `jq`, `zip`, `git`, and
`docker`, then maps those to supported tool languages:

| Language | Requires | Notes |
| -------- | -------- | ----- |
| `python` | python3 | always available (the skill itself needs it) |
| `bash` | bash + curl + jq | jq used for JSON handling in the bash template |
| `javascript` | node 18+ | uses global `fetch`; no npm install needed |
| `cli` | python3 | wraps local commands with the same safety rails |

Rules:

- Never generate a tool in a language whose runtime is missing; fall back to
  `python` (always present) and say so in the report.
- Generated tools are standard-library-only (Python) or dependency-free
  (Node 18+ fetch, bash+curl+jq). Any third-party dependency must be declared,
  version-pinned (`pkg==x.y.z`), and approved before use.
- Web3/blockchain RPC tools are generated as `python` HTTP tools whose
  `endpoint` is the RPC URL; credentials go in `auth_env_var` only.
