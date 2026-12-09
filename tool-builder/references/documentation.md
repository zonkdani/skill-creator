# Automatic Documentation

`scripts/generate_tool.py` writes `docs/<tool-name>.md` next to every
generated tool. It includes: description, language, endpoint/method, safety
limits (timeout, retries, response cap), auth mechanism (env var name only),
the full parameter table, a copy-pasteable usage example with a sample input,
the structured JSON output contract, and the self-test command.

## Rules

- Docs never contain credentials, real tokens, or internal hostnames; example
  inputs use placeholder values.
- Keep SKILL.md itself under the progressive-disclosure budget (~500 lines /
  ~5000 tokens); push detail into `references/` and load it on demand.
- After any tool update (`registry.py update`), regenerate the docs so the
  version history and the documentation never drift apart.
