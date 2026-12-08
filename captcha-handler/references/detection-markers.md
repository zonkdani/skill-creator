# Detection Markers

How `scripts/detect_captcha.py` recognizes each challenge type in a saved
HTML snapshot. Detection runs fully offline on the snapshot; no network calls.

## reCAPTCHA (Google)

| Marker | Example |
| ------ | ------- |
| Container class | `class="g-recaptcha"` |
| Response field | `id="g-recaptcha-response"` / `name="g-recaptcha-response"` |
| API script | `https://www.google.com/recaptcha/api.js` (also `/recaptcha/enterprise.js`) |
| JS API | `grecaptcha.render(...)`, `grecaptcha.execute(...)` |
| Site key attribute | `data-sitekey` on a recaptcha container |

Confidence is **high** when at least two distinct markers are present.

## hCaptcha

| Marker | Example |
| ------ | ------- |
| Container class | `class="h-captcha"` |
| Response field | `name="h-captcha-response"` |
| API script | `https://js.hcaptcha.com/1/api.js` |
| Site key attribute | `data-sitekey` on an h-captcha container |

## Cloudflare Turnstile

| Marker | Example |
| ------ | ------- |
| Container class | `class="cf-turnstile"` |
| Response field | `name="cf-turnstile-response"` |
| API script | `https://challenges.cloudflare.com/turnstile/v0/api.js` |
| Site key attribute | `data-sitekey` on a turnstile container |

Turnstile can run in invisible/managed mode, so also treat a page whose only
signal is the `challenges.cloudflare.com` script plus "verify you are human"
text as a possible Turnstile challenge (medium confidence).

## Cloudflare challenge interstitial

| Marker | Example |
| ------ | ------- |
| Challenge widget | `cf-chl-*`, `__cf_chl_*` |
| Wrapper | `id="cf-wrapper"`, `cf-browser-verification` |
| Script host | `challenges.cloudflare.com` |
| Page text | `Attention Required`, `Cloudflare Ray ID`, "Checking your browser" |

## Generic text hints

If no provider markers match, these visible phrases still count as a
possible challenge (medium confidence, unlabeled):

- "verify you are human"
- "verify that you are not a robot"
- "complete the security check"
- "unusual traffic"
- "are you a robot"

## Policy

Detection only decides **whether to pause and ask a human**. It never decides
how to answer a challenge, and the skill never automates the answering.
