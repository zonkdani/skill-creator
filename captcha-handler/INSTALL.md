# Installing captcha-handler

## Package layout

```
captcha-handler.zip
└── captcha-handler/
    ├── SKILL.md                  # metadata + instructions (required)
    ├── INSTALL.md                # this file
    ├── scripts/
    │   ├── detect_captcha.py     # detect reCAPTCHA / hCaptcha / Turnstile / CF challenge
    │   ├── captcha_state.py      # pause, persist progress, resume
    │   └── diagnose.py           # error diagnosis
    ├── references/
    │   ├── detection-markers.md
    │   ├── verification-flow.md
    │   └── troubleshooting.md
    ├── tests/
    │   └── test_captcha_handler.py
    └── assets/fixtures/          # sample pages used by the tests
```

## Requirements

- Python 3.8+ (standard library only) for the bundled scripts.
- A host agent (Muse) that can save page HTML snapshots and execute local
  scripts. No network access is required by the bundled scripts.

## Install

1. Unzip into the agent's skills directory so the skill folder is a direct
   child of it:

   ```
   <skills-dir>/captcha-handler/SKILL.md
   ```

   For example:

   ```
   unzip captcha-handler.zip -d ~/.muse/skills/
   ```

2. Confirm the layout with:

   ```
   ls ~/.muse/skills/captcha-handler/SKILL.md
   ```

3. Restart or reload the agent so it picks up the new skill metadata.

## Verify the installation

```bash
cd ~/.muse/skills/captcha-handler
python3 -m unittest discover -s tests -v
python3 scripts/detect_captcha.py assets/fixtures/turnstile.html
```

The detector should report Cloudflare Turnstile and exit with code 1.

## Notes

- The skill never solves or bypasses CAPTCHAs; it pauses and asks a human to
  verify in the authorized browser, then resumes the task.
- Keep the browser session alive during verification; only a non-secret
  session reference is stored in the state file.
