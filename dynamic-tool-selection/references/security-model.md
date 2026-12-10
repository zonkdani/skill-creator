# Security model

## Policy file

`assets/config/policy.example.json` (load with `--policy` or `policy_path` in
the dts config):

```json
{
  "denied_tools": ["cli:rm"],
  "denied_prefixes": ["mcp:prod-*"],
  "approval_required": ["cli:git push", "delete", "financial"],
  "allowed_paths": ["~/"],
  "max_parallel": 4
}
```

- `denied_tools` / `denied_prefixes`: exact ids or glob prefixes that must
  never run. The executor raises `PermissionDenied`; **fallback selection
  filters denied tools out**, so a denial cannot be bypassed by switching to
  another tool that wraps the same action.
- `approval_required`: glob patterns matched against `"<tool_id> <action>"`.
  Matching steps raise `ApprovalRequired` and fail closed unless the run was
  started with explicit `--approve`. The engine never auto-approves.
- `max_parallel`: upper bound for the execution thread pool.

## Hard rules enforced by the engine

1. No secret material is read, printed, logged, committed, or embedded.
   Logs contain tool ids, statuses, exit codes, and validation reasons — never
   environment variables or credential values.
2. Destructive or financial actions require explicit approval gates; the
   engine refuses rather than reroutes around them.
3. Discovery only records what exists on the host. No network calls, no
   invented runtimes or APIs.
4. Only `cli:` and `script:` capabilities are executed locally, with
   per-attempt timeouts. `skill:`/`mcp:` steps are deferred to the host.
5. Loop prevention: per-step `max_attempts`, a visited (tool, args) set, and
   a global executed-step cap.
6. Checkpoints and logs are written atomically and contain no secrets.

## Auditing

Validate and audit this skill with the bundled skill-creator tools:

```bash
python3 ../skill-creator/scripts/validate_skill.py dynamic-tool-selection
python3 ../skill-creator/scripts/audit_skill.py dynamic-tool-selection
python3 ../skill-creator/scripts/package_skill.py dynamic-tool-selection -o dynamic-tool-selection.zip
```
