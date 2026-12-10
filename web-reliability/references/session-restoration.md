# Safe session restoration

Use with `scripts/session_check.py`.

## What the check reports

- Cookie **names** and attributes (`Secure`, `HttpOnly`, `SameSite`,
  `Expires`, `Max-Age`, `Domain`, `Path`). Cookie **values are never read,
  printed, or stored** by the bundled script.
- Redirects to login/auth URLs and 401 responses as session-expiry signals.

## Restoring the user's own session

1. Confirm expiry via the signals above (401, redirect to a login URL,
   expired `Max-Age`/`Expires` on the session cookie).
2. Re-authenticate through the **normal login flow** the site provides.
3. Store any new credentials only in the user's approved secrets store or
   environment — never in files, logs, or chat output.
4. Re-run `session_check.py` to confirm a fresh session cookie is issued.

## Hard rules

- Never extract, replay, or share another user's session or cookies.
- Never print or log cookie values, tokens, or passwords.
- Never bypass an authentication wall; 401/403 are respected, not defeated.
- Session cookies should be `Secure` and `HttpOnly`; flag it if they are not,
  and recommend the site owner fix it.
