# Security Audit of Generated Code

Run `scripts/audit_tool.py <tool-or-dir>` before registering, packaging, or
running any generated tool. It scans for:

## Critical

- Private key blocks, cloud access keys, API tokens, JWTs, hardcoded
  credential assignments
- Remote code execution (pipe-to-shell), destructive recursive delete, disk
  overwrite

## High

- `eval(` / `shell=True` / `pickle.loads` on untrusted input <!-- audit-ignore -->
- Financial-transaction or destructive-database language without an approval
  gate; prompt-injection text; env-dump-to-network exfiltration patterns

## Medium

- `sudo` usage; unpinned entries in `requirements.txt` / `package.json`
  (every dependency must be `pkg==version` and approved)

## Rules for generated tools

1. Credentials come from environment variables only (`auth_env_var`); a real
   secret found in generated code means: flag it, remove it, tell the user to
   rotate it.
2. Destructive commands require an explicit `--allow-destructive` flag backed
   by prior user approval; security tests require a written, in-scope
   authorization reference and run against fixtures by default.
3. When this skill is packaged as a skill, the sibling `skill-creator`'s
   `audit_skill.py` is run over the whole directory as the final gate.
4. Lines that intentionally document dangerous patterns carry an
   `audit-ignore` marker so the scanner can distinguish documentation from
   live code.
