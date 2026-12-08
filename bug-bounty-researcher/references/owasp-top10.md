# OWASP Top 10 (2021) Analysis Checklist

For each category, note whether the target is affected, the evidence, and the
scope-checked endpoint. Validation of a candidate requires the active-testing
gate from [testing-protocol.md](testing-protocol.md).

1. **Broken Access Control** — can a user reach other users' objects by
   changing IDs/parameters? Check authorization on every endpoint, including
   API and direct-object references. Never access another user's data to
   prove it; use your own second account or a benign marker.
2. **Cryptographic Failures** — is data encrypted in transit and at rest?
   Check TLS configuration via passive observation, weak algorithms in source
   audit, and whether sensitive data appears in responses/logs.
3. **Injection** — do user inputs reach interpreters (SQL, OS, LDAP, XML)?
   Look for concatenated queries in source audit (`scan-source`), and validate
   with benign markers only. Never run destructive statements.
4. **Insecure Design** — missing rate limiting, missing authorization on
   business flows, trust-boundary violations visible in source.
5. **Security Misconfiguration** — default credentials, verbose error pages,
   unnecessary features, missing security headers (see `audit_target.py
   headers` output).
6. **Vulnerable and Outdated Components** — cross-check dependency manifests
   against `scan-source` results and current advisories.
7. **Identification and Authentication Failures** — weak password policy,
   missing MFA enforcement, session fixation, exposed session tokens. Do not
   steal or reuse tokens; report the weakness.
8. **Software and Data Integrity Failures** — unsigned updates, unsafe
   deserialization, CI/CD pipeline weaknesses visible in the repo.
9. **Security Logging and Monitoring Failures** — absence of logging on
   security-relevant events; check whether failed logins are recorded.
10. **Server-Side Request Forgery (SSRF)** — parameters that accept URLs.
    Validate only against in-scope, attacker-controlled echo endpoints you
    host locally; never make the server fetch internal/private addresses.

## Reporting each finding

Register every candidate with `scripts/dedup.py add`, then validate, score
with `scripts/cvss_calc.py`, attach evidence, and only then draft a report.
