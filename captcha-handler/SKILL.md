---
name: captcha-handler
description: >-
  Detect and handle CAPTCHA and human-verification challenges (reCAPTCHA, hCaptcha,
  Cloudflare Turnstile, Cloudflare challenge pages) that Muse encounters while
  browsing or automating a website. Use when a page shows a CAPTCHA widget, a
  verification interstitial, or a 403 challenge page. The skill pauses the task,
  requests human assistance for manual verification in the authorized browser,
  preserves the browser session and task progress, resumes automatically after
  successful verification, diagnoses verification errors, and respects website
  access restrictions. It never solves or bypasses a CAPTCHA automatically.
license: Apache-2.0
compatibility: >-
  Bundled scripts require Python 3.8+ (standard library only). No network access is
  required by the bundled scripts; detection runs on locally saved page snapshots.
  The host agent (Muse) must provide a browser session or a way to save page HTML.
metadata:
  author: vibe-code
  version: "1.0.0"
---

# CAPTCHA Handler

Detects CAPTCHA and human-verification challenges during web tasks, pauses the
task for a human to verify in the authorized browser, then resumes exactly where
it left off. It never attempts to solve, bypass, or automate around a CAPTCHA.

## Safety rules (always apply)

1. **Never solve or bypass a CAPTCHA.** Do not use solving services, click farms,
   or scripts that answer challenges. The only supported path is a human solving
   the challenge manually in the authorized browser.
2. **Respect website access restrictions.** If a site's robots.txt, Terms of
   Service, or an explicit block (403, rate limit, bot detection) forbids
   automated access, stop the task and report the restriction to the user. Do
   not retry in a loop or change identity to evade the block.
3. **Never handle credentials.** Do not read, print, log, store, or transmit
   passwords, session cookies, API keys, or other secrets. The skill stores only
   a non-secret reference to the browser session (for example a profile path).

## Workflow

### 1. Capture a page snapshot

When a task appears stuck or a challenge is suspected, save the current page
HTML locally (for example `snapshot.html`) and note the URL. Do not include
cookies or credentials in the snapshot.

### 2. Detect the challenge

Run the detector on the snapshot:

```
python3 scripts/detect_captcha.py snapshot.html
```

It prints JSON listing each detected provider (reCAPTCHA, hCaptcha, Cloudflare
Turnstile, Cloudflare challenge page), the markers found, and a recommended
action. Exit code is 1 when a challenge is detected, 0 when the page is clean.
See [references/detection-markers.md](references/detection-markers.md) for the
full marker table. If nothing is detected but the page still looks wrong, check
the page title and visible text for words like "verify you are human".

### 3. Record task progress and pause

Before pausing, persist the task state so nothing is lost:

```
python3 scripts/captcha_state.py start --task "<what the task was doing>"
python3 scripts/captcha_state.py await-human --provider <provider> --url <url> --note "<why>"
```

This writes a JSON state file (default `.captcha-state.json`) with the task
description, URL, provider, status `awaiting-human-verification`, a timestamped
history, and an optional non-secret browser session reference. Keep the
browser session (profile/cookies) alive; do not close or reset it.

### 4. Request human assistance

Ask the user to complete the verification manually in the already-authorized
browser session. State clearly: which site, which challenge type, and that the
task is paused. Wait for the user to confirm the challenge is solved.

### 5. Confirm and resume

After the user confirms, re-run detection on a fresh snapshot to confirm the
challenge is gone:

```
python3 scripts/detect_captcha.py fresh-snapshot.html
python3 scripts/captcha_state.py verified --provider <provider>
python3 scripts/captcha_state.py resume
```

`resume` prints the saved task description, URL, and progress notes so the
task continues automatically from the recorded point. If detection still finds
a challenge, go back to step 4.

### 6. Diagnose verification errors

If verification fails or the page errors out:

```
python3 scripts/diagnose.py --code <error-code> --message "<what happened>"
```

or, to diagnose from the state file:

```
python3 scripts/diagnose.py --state .captcha-state.json
```

It returns likely causes and next steps, including when the correct action is
to stop because the website restricts automated access. See
[references/troubleshooting.md](references/troubleshooting.md).

### 7. Respect access restrictions

If diagnosis shows a hard block (403, permanent challenge loop, ToS prohibition),
mark the state as `blocked` and stop:

```
python3 scripts/captcha_state.py error --code site-blocked --message "<details>"
```

Report the restriction to the user instead of retrying.

## Bundled resources

- `scripts/detect_captcha.py` — detect reCAPTCHA, hCaptcha, Turnstile, and Cloudflare challenge pages in a saved HTML snapshot.
- `scripts/captcha_state.py` — save/resume task progress and track verification status in a JSON state file.
- `scripts/diagnose.py` — diagnose verification errors and recommend next steps.
- `references/detection-markers.md` — detection markers per provider.
- `references/verification-flow.md` — human-in-the-loop flow and session preservation details.
- `references/troubleshooting.md` — error diagnosis matrix and access-restriction policy.
- `tests/test_captcha_handler.py` — unit tests; run `python3 -m unittest discover -s tests -v`.
- `assets/fixtures/` — sample pages for testing detection.
- `INSTALL.md` — installation instructions.
