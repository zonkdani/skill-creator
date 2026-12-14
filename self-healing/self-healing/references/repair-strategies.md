# Repair Strategies (alternative execution playbook)

Strategies are always tried least-invasive first. `approval: none` steps are
safe for the agent to run on its own; `approval: user` steps require explicit
user approval and are never executed by scripts automatically.

## rate_limit
1. Retry with exponential backoff + jitter; honor `Retry-After` when present. (none)
2. Serialize requests instead of running them in parallel. (none)
3. Reduce payload/context size to lower token consumption. (none)

## timeout
1. Retry with a larger per-request timeout. (none)
2. Raise the client timeout setting. (none)
3. Split the task into smaller requests. (none)

## network_error
1. Bounded retry; transient failures usually recover. (none)
2. Verify local connectivity/DNS before blaming the API. (none)
3. Switch to an alternative endpoint/region if one is configured. (user)

## api_error
1. Confirm required credential env vars are set — names only, never values. (none)
2. Validate the request payload against the API schema. (none)
3. For 5xx only: bounded retry with backoff. (none)
4. Fall back to an alternative model or endpoint. (user)

## dependency_error
1. Reimplement the need with the standard library. (none)
2. Use an already-installed tool with the same capability (see `env_detect.py`). (none)
3. Install the missing package — only with explicit user approval. (user)

## config_error
1. Load documented defaults for missing keys. (none)
2. Repair malformed config syntax — checkpoint the file first. (user)
3. Ask the user for missing values; never guess credentials. (user)

## script_error
1. Read the traceback and fix the root cause — checkpoint the file first. (user)
2. Add input validation so bad input fails fast with a clear message. (none)
3. Roll back to the last checkpoint and retry a different approach. (none)

## permission_error
1. Ask the user; never modify permissions or bypass restrictions. (user)
2. Use a resource the agent is already authorized to access. (none)

## unknown
1. Collect full logs/output before acting. (none)
2. Consult the knowledge base for similar past errors. (none)
3. Escalate to the user with the diagnosis. (user)

## After every strategy

Run `scripts/validate_repair.py` to confirm the fix and run regression
checks, then record the outcome in the knowledge base. If the repair made
things worse, roll back with `scripts/heal.py rollback --checkpoint <id>`.
