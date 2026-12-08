# Program Scope and Policy Analysis

Before any testing, convert the program's published policy into a machine-
checkable scope file.

## What to extract

1. **Program identity**: platform (HackerOne, Bugcrowd, Immunefi, ...),
   program handle, policy URL, disclosure terms, safe-harbor clause.
2. **In-scope assets**: domains, wildcards, IP ranges, URLs, mobile apps,
   smart contracts, source repos. Record each as a typed entry:
   - `{"type": "domain", "value": "example.com"}` — the domain and its subdomains
   - `{"type": "wildcard", "value": "example.com"}` — subdomains only
   - `{"type": "ip", "value": "203.0.113.10"}` or `{"type": "cidr", "value": "203.0.113.0/24"}`
3. **Out-of-scope assets**: explicitly excluded hosts, third-party services,
   staging vs production distinctions. Out-of-scope entries always win over
   in-scope entries in `scripts/scope_guard.py`.
4. **Rules**: rate limits, prohibited techniques (no DoS, no social
   engineering, no physical attacks), bounty table, response SLAs.
5. **Authorization**: who authorized the engagement, reference to the written
   permission, expiration date.

## Scope file shape

See [assets/templates/scope.example.json](assets/templates/scope.example.json)
and [assets/templates/authorization.example.json](assets/templates/authorization.example.json).

## Policy red flags — stop and ask the user

- The policy contradicts what the user asked for (e.g. user asks to test a
  target the policy excludes).
- No safe-harbor language and no clear authorization.
- Vague scope ("the whole internet is in scope").
- Requests to access user data or to run destructive tests.

When in doubt, treat the target as out of scope and ask the user.
