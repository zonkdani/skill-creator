---
name: network-diagnostics
description: >-
  Diagnose network and access problems from the command line: detect the
  public IP, look up ASN and IP reputation, run DNS diagnostics, probe HTTP
  endpoints and interpret 401/403/429/5xx responses, distinguish website-side
  blocking from platform-level restrictions, apply compliant rate-limit
  backoff, and optionally run an authorized read-only connectivity check from
  a VPS you own. Use when a site returns errors, a request is blocked or rate
  limited, DNS resolution fails, or connectivity seems broken. Diagnostics
  only: this skill never bypasses website bans, security controls, or rate
  limits.
license: Apache-2.0
compatibility: >-
  Bundled scripts require Python 3.8+ (standard library only). Probes need
  outbound HTTPS. The optional VPS check needs ssh access to a host you own
  or are explicitly authorized to use, plus the --i-authorize flag.
metadata:
  author: vibe-code
  version: "1.0.0"
---

# Network Diagnostics

A diagnostic skill for answering "why can't I reach this, and what does this
response actually mean?" It gathers facts (public IP, ASN, reputation, DNS
answers, HTTP status and headers, rate-limit headers) and classifies them so
the user can decide the next step. It is strictly observational: it never
attempts to bypass a block, ban, WAF rule, or rate limit, and it performs at
most one request per probe by default.

## When to use

Trigger on phrases like "why is this site blocked", "I get a 403", "I'm rate
limited / 429", "DNS isn't resolving", "what's my public IP", "is this site
down for everyone", "check my IP reputation", or "diagnose this connection".

## Workflow

1. **Clarify the target.** Ask which URL, host, or IP the user means if it is
   not obvious. Confirm the goal is diagnosis, not circumvention.
2. **Gather the basics.** Run `scripts/public_ip.py` to establish the
   client's public IP and `scripts/reputation.py <ip>` for ASN and abuse
   reputation. Reputation lookups that need an API key read it from the
   environment (e.g. `ABUSEIPDB_API_KEY`); never hardcode or print keys.
3. **Check DNS.** Run `scripts/dns_diag.py <domain>` and compare the local
   resolver against public resolvers. See [references/dns-guide.md](references/dns-guide.md).
4. **Probe the endpoint.** Run `scripts/http_probe.py <url>` once. It reports
   the status code, key headers, and a classification. Interpret 401/403/429
   and 5xx with [references/http-status-guide.md](references/http-status-guide.md).
5. **Classify the block.** Decide whether the response indicates a
   website-side block (IP ban, geo-block, WAF rule) or a platform-level
   restriction, using [references/blocking-vs-restriction.md](references/blocking-vs-restriction.md).
   State the distinction plainly; do not help evade either kind.
6. **Handle rate limits compliantly.** Run `scripts/rate_limit.py` with the
   observed `Retry-After` / `X-RateLimit-*` headers (or `--probe <url>`) to
   compute the wait time and a respectful backoff schedule. Always honor the
   server's limit; never suggest or implement evasion.
7. **Optional external vantage point.** Only if the user owns or is
   explicitly authorized to use a remote host and passes `--i-authorize`,
   run `scripts/vps_check.py --host <ssh-host> --url <url> --i-authorize` to
   test reachability from that one vantage point (useful to tell "blocked for
   my IP" from "blocked for everyone"). Policy: [references/vps-check.md](references/vps-check.md).
8. **Report.** Summarize findings with [assets/templates/report.md.tmpl](assets/templates/report.md.tmpl):
   what was tested, observed facts, classification, and recommended next
   steps (contact the site owner, wait out the rate limit, fix local DNS,
   etc.).

## Safety rules

- One request per probe unless the user explicitly asks for more; never loop
  or hammer a server.
- Never bypass, evade, or advise evading blocks, bans, Sentinel/platform
  restrictions, CAPTCHAs, or rate limits. Comply and back off.
- Never print, log, or embed secrets; API keys come from environment variables
  only.
- The VPS check is read-only, single-request, and requires explicit
  authorization; it must not be used to route around a ban.
- Do not modify local network configuration, firewall, or DNS settings.

## Bundled resources

- `scripts/public_ip.py` — detect public IP via multiple independent endpoints.
- `scripts/reputation.py` — ASN, org, country, and abuse reputation for an IP.
- `scripts/dns_diag.py` — DNS answers from the local resolver and public DoH resolvers.
- `scripts/http_probe.py` — single HTTP probe with status classification and header capture.
- `scripts/rate_limit.py` — compute compliant wait/backoff from rate-limit headers.
- `scripts/vps_check.py` — authorized, read-only connectivity check from an external host.
- `references/http-status-guide.md` — interpreting HTTP status codes and headers.
- `references/dns-guide.md` — interpreting DNS diagnostic output.
- `references/blocking-vs-restriction.md` — website-side blocks vs platform restrictions.
- `references/vps-check.md` — policy for the authorized external vantage point.
- `assets/templates/report.md.tmpl` — diagnostic report template.
