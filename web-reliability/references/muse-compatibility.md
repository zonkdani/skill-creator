# Muse host compatibility notes

This skill is designed to run under the Muse host agent.

## Constraints honored

- **Standard library only** for all bundled scripts (Python 3.8+); no
  mandatory third-party dependencies. Headless rendering uses Playwright or
  Selenium only if already installed on the host.
- **JSON output** from every script, so Muse can parse results directly.
- **Non-interactive**: scripts take arguments, never prompt.
- **Low-volume network use**: one request per check by default; stability
  probes are capped (max 20) and stop on 429.
- **No secrets**: cookie values, tokens, and credentials are never read,
  printed, or persisted; anything sensitive comes from environment variables.
- **Approval gates respected**: nothing destructive, financial, or
  customer-visible happens without explicit user approval.

## Progressive disclosure

`SKILL.md` stays small; detail lives in `references/` and logic in `scripts/`,
loaded only when needed.
