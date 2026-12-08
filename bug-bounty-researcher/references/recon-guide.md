# Authorized Passive Reconnaissance

Passive recon observes in-scope targets without sending crafted input. All
commands below require a valid scope file; the guard runs before any request.

## Steps

1. **Confirm scope**: `scope_guard.py check --scope scope.json --target <host>`.
2. **Header inventory**: `audit_target.py headers --target https://example.com --scope scope.json`
   Reports status, server banner, and the presence of:
   `Content-Security-Policy`, `X-Frame-Options`, `X-Content-Type-Options`,
   `Strict-Transport-Security`, `Referrer-Policy`, `Permissions-Policy`.
   Missing headers on sensitive pages are candidates for low-severity findings.
3. **Technology fingerprinting (passive)**: observe `Server`, `X-Powered-By`,
   cookie names, and HTML/CSS/JS file paths in the response body. Cross-check
   observed versions against public vulnerability databases.
4. **Public attack surface**: DNS records, certificate transparency logs,
   robots.txt, sitemap.xml, and well-known paths — using plain GET requests to
   in-scope hosts only.
5. **Source and dependency audit** for in-scope repositories:
   `audit_target.py scan-source --path ./checkout` flags dependency manifests
   with known-vulnerable versions and greps source for risky patterns
   (hardcoded credentials, concatenated SQL, unsafe deserialization,
   shell execution with user-controlled input).

## Rules

- GET/HEAD only. No scanning, no brute forcing, no fuzzing in this phase.
- Respect rate limits: wrap each request with `rate_limit.py consume`.
- Never follow redirects or embedded links into out-of-scope hosts.
- Record everything in the progress log (`scripts/progress.py record-step`).
