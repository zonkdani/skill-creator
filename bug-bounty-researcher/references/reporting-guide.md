# Reporting Guide: HackerOne, Bugcrowd, Immunefi

## Report quality bar

A professional report contains:

1. Clear title naming the vulnerability class and affected component.
2. Scope confirmation (target is in scope, authorization reference).
3. CVSS v3.1 vector and base score (`scripts/cvss_calc.py`).
4. Step-by-step reproduction with exact, minimal, benign requests.
5. Evidence: hashed transcripts (`scripts/evidence.py`), screenshots
   described in text, and the reproducibility check result.
6. Impact statement in business terms, without exaggeration.
7. Remediation guidance.
8. Honest false-positive handling: duplicates withdrawn, non-reproducible
   findings marked as such (`scripts/dedup.py filter-fp`).

## Platform specifics

- **HackerOne**: use [assets/templates/hackerone-report.md](assets/templates/hackerone-report.md).
  Structured fields: severity, weakness (CWE), and affected asset.
- **Bugcrowd**: use [assets/templates/bugcrowd-report.md](assets/templates/bugcrowd-report.md).
  Include the target's VRT category where applicable.
- **Immunefi**: use [assets/templates/immunefi-report.md](assets/templates/immunefi-report.md).
  Emphasize impact on funds/contract invariants, PoC quality, and the exact
  contract addresses in scope.

## Generation and submission

```
python3 scripts/report_gen.py generate --platform hackerone \
  --finding finding.json --template-dir assets/templates -o draft.md
```

`report_gen.py` refuses unverified findings. Drafts are for human review;
submission is always manual, after the researcher re-reads the report.

## Disclosure

Respect the program's disclosure timeline. Do not publish before the fix is
deployed and the program permits disclosure.
