# Integration with Sibling Skills

When these skills are installed alongside `tool-builder`, delegate instead of
duplicating:

- **skill-creator** — run `skill-creator/scripts/validate_skill.py` and
  `skill-creator/scripts/audit_skill.py` on any skill this skill packages,
  and `package_skill.py` to produce the installable zip.
- **self-healing** — when a generated tool fails repeatedly in production,
  hand the failure report (structured JSON error + `--verbose` test output) to
  the self-healing skill for diagnosis and repair, then re-register the fixed
  tool with `registry.py update`.
- **captcha-handler** — browser-automation tools must stop and delegate when a
  page presents a CAPTCHA; never automate around verification challenges.
- **bug-bounty-researcher** — authorized security-testing tools are generated
  only with a written scope file from that skill; out-of-scope targets are
  refused, and all test runs default to local fixtures/mocks.

## Capability domains

- **Web3 / blockchain RPC:** generate `python` HTTP tools with the RPC endpoint
  as `endpoint` and the API key in `auth_env_var`; methods map to JSON-RPC
  POST bodies.
- **Data analysis:** `cli` wrappers around local analysis commands with JSON
  input validation and size-capped output.
- **Research:** fetch + summarize tools against documented endpoints; respect
  robots.txt and rate limits.
- **Browser automation:** generate only steps that respect site restrictions
  and delegate CAPTCHAs to captcha-handler.
