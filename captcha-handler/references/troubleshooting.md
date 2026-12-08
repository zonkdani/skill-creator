# Troubleshooting and Access-Restriction Policy

Diagnosis matrix used by `scripts/diagnose.py`. When in doubt, prefer stopping
and reporting over retrying.

## Error codes

| Code | Meaning | Likely causes | Next steps |
| ---- | ------- | ------------- | ---------- |
| `timeout` | Challenge expired | Human too slow; idle session | Reload in same session, ask human again, re-detect on fresh snapshot |
| `challenge-loop` | Challenge keeps returning | Session flagged; missing cookies | Verify in the real authorized browser; after two failures mark `site-blocked` and stop |
| `site-blocked` | Hard block from the site | 403/429, bot detection, robots.txt/ToS prohibition | Stop; report the restriction to the user; never evade |
| `session-expired` | Login/session gone | Browser closed; session timed out | Re-authenticate the human, update session ref, retry once |
| `invalid-sitekey` | Widget present but inactive | Misconfigured embed; script only | Ask the human if a challenge is visible; medium confidence means continue |
| `not-detected` | No known markers | Custom/unlabeled widget | Check text hints; save a fresh snapshot and re-run detection |

## Access-restriction policy

- If the website signals that automated access is not allowed (403, 429,
  CAPTCHA loop that persists after human verification, robots.txt
  disallowance, ToS prohibition), the correct behavior is to **stop and
  report**, not to retry, evade, rotate identity, or use external solving
  services.
- Mark the state `blocked` via `captcha_state.py error --code site-blocked`
  and tell the user which restriction was hit and where.

## Debugging checklist

1. Re-run `scripts/detect_captcha.py` on a **fresh** snapshot — stale
   snapshots cause false positives and false negatives.
2. Check `captcha_state.py status` to see the recorded history and progress
   notes.
3. Run `scripts/diagnose.py --state <state-file>` to read the last error.
4. Confirm the browser session reference points at the profile the human
   actually verified in.
5. If the skill's scripts are edited, re-run
   `python3 -m unittest discover -s tests -v`.
