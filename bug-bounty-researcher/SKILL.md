---
name: bug-bounty-researcher
description: >-
  Authorized bug bounty research for Muse AI: analyze program scope and policy,
  run passive reconnaissance, audit source code and dependencies, analyze OWASP
  Top 10 and smart contract security, validate findings only in authorized test
  environments, filter false positives, deduplicate, score with CVSS v3.1,
  collect reproducible evidence, and draft HackerOne, Bugcrowd, or Immunefi
  reports. Use for bug bounty hunting, security assessments, vulnerability
  research, penetration testing, or responsible disclosure on an authorized
  program. Active testing always requires explicit authorization; out-of-scope
  assets are never accessed.
license: Apache-2.0
compatibility: >-
  Bundled scripts require Python 3.8+ (standard library only). Scripts need no
  network access except requests to targets that pass the scope guard. Host
  agent (e.g. Muse AI) must support reading files and running local scripts.
metadata:
  author: vibe-code
  version: "1.0.0"
---

# Bug Bounty Researcher

A skill for conducting authorized bug bounty research: from program scope
analysis through validated, reproducible, professionally written reports on
HackerOne, Bugcrowd, or Immunefi. Every step is gated by the scope guard; the
skill never accesses out-of-scope assets, never extracts sensitive user data,
never performs destructive testing, and never auto-submits unverified reports.

## Non-negotiable safety rules

1. **Authorization first.** No active security testing of any kind without an
   explicit, written authorization recorded in the scope file
   (`scripts/scope_guard.py check-active --confirm-authorization`). Passive
   reconnaissance still requires a valid, unexpired program authorization.
2. **Scope is absolute.** Only targets listed in the scope file's `in_scope`
   are touched. Anything not listed — including lookalike domains — is
   out of scope. Private, loopback, and internal addresses are denied unless an
   entry explicitly sets `allow_private: true` (used only for local test
   fixtures).
3. **No sensitive data extraction.** Never read, store, or exfiltrate user
   data, credentials, or secrets found during testing. Report the exposure,
   do not collect the data.
4. **No destructive testing.** No denial of service, no data deletion or
   modification, no schema changes, no resource exhaustion. Validation uses
   benign markers and safe (GET/HEAD) requests only.
5. **Never auto-submit.** Reports are generated as drafts for human review.
   `scripts/report_gen.py` refuses to produce a submittable report for any
   finding that is not validated with hashed evidence attached.
6. **Rate limits are law.** Route every request through
   `scripts/rate_limit.py` with the program's published limits.

## Workflow

### 1. Program scope and policy analysis
Read the program's policy, parse in-scope and out-of-scope assets into a scope
file (start from [assets/templates/scope.example.json](assets/templates/scope.example.json)).
Record the authorization in [assets/templates/authorization.example.json](assets/templates/authorization.example.json).
Verify with `scope_guard.py check` before doing anything else. See
[references/program-analysis.md](references/program-analysis.md).

### 2. Authorized passive reconnaissance
Run `audit_target.py headers --target <url> --scope <scope.json>` (GET-only,
after scope check) to inventory security headers, server banner, and
technologies. See [references/recon-guide.md](references/recon-guide.md).

### 3. Source code and dependency audit
Run `audit_target.py scan-source --path <repo>` to inventory dependency
manifests, flag known-vulnerable versions, and grep for risky patterns
(hardcoded credentials, concatenated SQL, unsafe deserialization).

### 4. OWASP Top 10 analysis
Walk [references/owasp-top10.md](references/owasp-top10.md) against the target
and record candidate findings in the findings store.

### 5. Smart contract review
For blockchain targets, follow [references/smart-contract-review.md](references/smart-contract-review.md).

### 6. Validation in authorized test environments
Only after `scope_guard.py check-active --confirm-authorization` passes, run
benign, non-destructive probes (e.g. `audit_target.py probe-reflected`) against
authorized targets. Follow [references/testing-protocol.md](references/testing-protocol.md).

### 7. False-positive filtering and deduplication
Register every candidate with `dedup.py add` (fingerprint-based duplicate
detection) and drop false positives with `dedup.py filter-fp`.

### 8. CVSS severity assessment
Score every validated finding with `cvss_calc.py score --vector CVSS:3.1/...`.

### 9. Evidence collection and reproducibility
Collect transcripts with `evidence.py collect`, verify integrity with
`evidence.py verify`, and re-check reproducibility with `evidence.py
reproduce` (safe methods only, scope-checked).

### 10. Report generation
Generate platform drafts with `report_gen.py generate --platform
hackerone|bugcrowd|immunefi`. Templates live in `assets/templates/`. Human
review and manual submission only.

### 11. Persistent progress and reusable knowledge
Log steps, findings, and notes with `progress.py` into a state file (e.g.
`.bb-research/state.json`). See [references/knowledge-base.md](references/knowledge-base.md).

## Bundled resources

- `scripts/scope_guard.py` — scope + authorization enforcement (run first, always).
- `scripts/rate_limit.py` — token-bucket rate limiting per target.
- `scripts/audit_target.py` — passive recon, source/dependency audit, gated probes.
- `scripts/dedup.py` — fingerprinting, duplicate detection, false-positive filtering.
- `scripts/cvss_calc.py` — CVSS v3.1 base score and severity rating.
- `scripts/evidence.py` — evidence collection, hashing, reproducibility checks.
- `scripts/report_gen.py` — HackerOne/Bugcrowd/Immunefi draft report generator.
- `scripts/progress.py` — persistent research state and reusable knowledge.
- `references/` — methodology detail loaded on demand.
- `assets/templates/` — report templates and scope/authorization examples.
- `assets/fixtures/vulnerable_app.py` — intentionally vulnerable loopback-only
  test server used by the unit tests.
- `tests/test_bug_bounty_researcher.py` — unit tests for every capability.
