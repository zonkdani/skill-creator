# JavaScript rendering diagnosis

Use with `scripts/js_render_check.py` and `scripts/browser_probe.py`.

## Why pages fail without JS

Many modern pages ship an almost-empty HTML shell and build content with
JavaScript (SPA frameworks, hydration). A plain HTTP fetch sees little or no
text even though a real browser shows a full page.

## Heuristics used

- **Low text-to-markup ratio** (< ~0.05): mostly markup, little text.
- **Empty root container**: `<div id="root"></div>`-style shells.
- **SPA markers**: `__NEXT_DATA__`, `__INITIAL_STATE__`, `ng-app`, `data-reactroot`.
- **High script density** (> 20 script tags).

If any trigger fires, the page likely requires JS rendering.

## Rendering options

1. Run `browser_probe.py` to see what the host has (chromium/firefox,
   playwright/selenium, node).
2. If a headless browser is available, `js_render_check.py --render <url>`
   renders the page and compares extracted text length with raw HTML text.
3. If no browser is available, report that rendering could not be verified and
   rely on the heuristics plus `connection_stability.py` to rule out network
   causes.

## Scope

Rendering is read-only. Do not use it to bypass bot protection, paywalls, or
access controls.
