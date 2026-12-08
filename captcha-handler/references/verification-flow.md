# Human Verification Flow and Session Preservation

Step-by-step flow the agent follows when a challenge is detected. The goal is
that the human solves the challenge once, in the browser they already trust,
and the automated task continues without losing progress.

## Flow

1. **Snapshot.** Save the current page HTML to a local file. Never include
   cookies, authorization headers, or credentials in the snapshot.
2. **Detect.** Run `scripts/detect_captcha.py snapshot.html`. Confirm the
   provider and confidence.
3. **Persist progress.** Run `scripts/captcha_state.py start` (once per task)
   then `await-human` with the provider, URL, and a note. This records the
   task description, the last progress note, and a non-secret session
   reference (for example the browser profile path).
4. **Pause and ask.** Tell the user exactly what to do: open the URL in the
   authorized browser session and complete the challenge manually. The agent
   waits.
5. **Confirm.** After the user confirms, save a fresh snapshot and re-run
   detection. The challenge must be gone before resuming.
6. **Resume.** Run `captcha_state.py verified` then `resume`. The resume
   output contains the original task description, URL, and progress notes so
   the task continues from the recorded point in the same browser session.
7. **On failure.** Run `scripts/diagnose.py` with the error code and follow
   its next steps. If the site blocks automation, stop and report.

## Session preservation rules

- Keep the same browser profile/session across the pause. Do not open a fresh
  incognito window, clear cookies, or sign out.
- Store only a **non-secret reference** to the session (a path or label) in
  the state file. Never store cookies, session identifiers, passwords, or API
  keys in the state file, snapshots, logs, or commit history.
- If the session expires, re-authenticate the human first, then retry once.

## State file

Default location: `.captcha-state.json` in the working directory (override
with `--state`). Shape:

```json
{
  "version": 1,
  "status": "awaiting-human-verification",
  "task": "Fill the signup form",
  "url": "https://example.com/signup",
  "provider": "recaptcha",
  "session_ref": "/home/user/browser-profile",
  "progress_notes": [{"time": "...", "note": "..."}],
  "history": [{"time": "...", "event": "await-human", "provider": "recaptcha"}]
}
```

Valid statuses: `running`, `awaiting-human-verification`, `verified`,
`error`, `blocked`.
