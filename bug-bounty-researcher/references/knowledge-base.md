# Persistent Research Progress and Reusable Knowledge

Keep a state file per engagement in the project workspace (recommended:
`.bb-research/state.json`). It makes research resumable and turns each
engagement into reusable knowledge.

## State file

```json
{
  "program": "example-program",
  "steps": [{"ts": "...", "text": "passive recon complete"}],
  "findings": [{"title": "...", "fingerprint": "sha256...", "...": "..."}],
  "notes": [{"ts": "...", "text": "reusable technique: ..."}]
}
```

## Commands

```
python3 scripts/progress.py init --state .bb-research/state.json --program example-program
python3 scripts/progress.py record-step --state .bb-research/state.json --text "..."
python3 scripts/progress.py record-note --state .bb-research/state.json --text "..."
python3 scripts/progress.py link-finding --state .bb-research/state.json --finding finding.json
python3 scripts/progress.py summary --state .bb-research/state.json
```

## Reusable knowledge worth saving

- Program-specific quirks (rate limits, WAF behavior, scope edge cases).
- Fingerprint patterns that produced real findings.
- Templates and checklists that worked — copy them into this skill's
  `references/` so the next engagement starts from proven material.
- Lessons from false positives: what looked exploitable but was not, and why.
