---
name: web-reliability
description: >-
  Diagnose and recover from web/browser reliability problems: classify browser
  and network errors (DNS, TLS, timeouts, resets, HTTP 5xx/403/429), test
  connection stability with spaced low-volume probes, inspect session/cookie
  health without exposing values, detect JavaScript-dependent pages and check
  headless rendering, and restore the user's own sessions safely. Use when a
  page fails to load, a session drops, content appears blank until JS runs,
  or a connection is unstable. Compatible with the Muse host agent.
  Optionally delegates deeper network analysis to the network-diagnostics
  skill when it is installed. Never bypasses blocks, steals sessions, or
  evades rate limits.
license: Apache-2.0
compatibility: >-
  Bundled scripts require Python 3.8+ (standard library only). Probes need
  outbound HTTPS. Headless rendering is optional and used only if Playwright
  or Selenium is already installed on the host. network-diagnostics is an
  optional dependency, not required.
metadata:
  author: vibe-code
  version: "1.0.0"
---

# Web Reliability

Helps the agent diagnose why a web page or API is failing and recover
gracefully: classify the error, check connection stability, verify session
health, determine whether JavaScript rendering is required, and apply
bounded, respectful retries. It works standalone and can optionally hand off
to the `network-diagnostics` skill for IP/DNS/reputation analysis when that
skill is installed.

## When to use

Trigger on phrases like "page won't load", "ERR_CONNECTION_TIMED_OUT",
"session expired / logged out", "blank page", "works in a real browser but
not here", "is this site down", "connection keeps dropping", "retry this
request safely".

## Workflow

1. **Classify the error.** Run `scripts/error_classifier.py --error "<message>"`
   or `--status <code>` to map browser/network errors and HTTP statuses to a
   category and a concrete recovery step. See [references/browser-errors.md](references/browser-errors.md).
2. **Check connection stability.** Run `scripts/connection_stability.py <url>`
   (default 5 probes, 2s apart; capped at 20). It reports success rate and
   latency spread. It stops immediately on 429 and honors `Retry-After`.
3. **Check session health.** Run `scripts/session_check.py <url>`. It reports
   cookie names and attributes only — never cookie values — plus login-redirect
   signals. See [references/session-restoration.md](references/session-restoration.md).
4. **Check JavaScript rendering.** Run `scripts/js_render_check.py <url>` to
   detect JS-dependent pages; with `--render` it uses an already-installed
   headless browser if available. Run `scripts/browser_probe.py` first to see
   what the host supports. See [references/js-rendering.md](references/js-rendering.md).
5. **Optional deeper network analysis.** If the `network-diagnostics` skill is
   installed (sibling directory or same skills root), delegate: public IP,
   ASN/reputation, DNS comparison, and rate-limit backoff. See
   [references/network-diagnostics-integration.md](references/network-diagnostics-integration.md).
6. **Recover.** Apply the classifier's recovery step with capped retries and
   exponential backoff (max 3 retries). For sessions, re-authenticate through
   the normal login flow; never reuse or extract other users' sessions.
7. **Report.** Summarize with [assets/templates/reliability-report.md.tmpl](assets/templates/reliability-report.md.tmpl).

## Safety rules

- Low and slow: few requests, spaced out, stop on 429 and honor `Retry-After`.
- Never print, log, or store cookie values, tokens, or credentials; session
  checks report names and attributes only.
- Session restoration means the user's own session via the normal
  re-authentication flow — never session hijacking or replay of others'
  sessions.
- Never bypass blocks, CAPTCHAs, or rate limits; classify and comply.
- Headless rendering is read-only and only uses tools already installed.

## Bundled resources

- `scripts/error_classifier.py` — map errors/statuses to category + recovery.
- `scripts/connection_stability.py` — spaced probes with latency statistics.
- `scripts/session_check.py` — cookie attribute and session-expiry signals (values never exposed).
- `scripts/js_render_check.py` — detect JS-dependent pages; optional headless render.
- `scripts/browser_probe.py` — detect available browser automation on the host.
- `references/browser-errors.md` — error code interpretation and recovery.
- `references/session-restoration.md` — safe session recovery guidance.
- `references/js-rendering.md` — JavaScript rendering diagnosis.
- `references/muse-compatibility.md` — Muse host compatibility notes.
- `references/network-diagnostics-integration.md` — optional network-diagnostics handoff.
- `assets/templates/reliability-report.md.tmpl` — report template.
