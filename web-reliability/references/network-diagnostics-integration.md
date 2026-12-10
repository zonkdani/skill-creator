# Optional integration with network-diagnostics

`web-reliability` works standalone. When the **network-diagnostics** skill is
also installed (sibling directory `network-diagnostics/`, e.g. after its pull
request merges), delegate deeper network analysis to it:

| Symptom | Delegate to |
| ------- | ----------- |
| DNS failures, resolver disagreement | `network-diagnostics/scripts/dns_diag.py <domain>` |
| Suspected IP block / WAF 403 | `network-diagnostics/scripts/reputation.py <ip>` and `public_ip.py` |
| Rate limiting (429) | `network-diagnostics/scripts/rate_limit.py` for compliant wait |
| General reachability | `network-diagnostics/scripts/http_probe.py <url>` |
| Block specific to this IP vs general | `network-diagnostics/scripts/vps_check.py` (only with explicit `--i-authorize`) |

## How to detect it

Check for the sibling directory `network-diagnostics/SKILL.md` at runtime. If
absent, skip delegation and rely on this skill's own checks. Never install or
modify the other skill from here.

## Shared rules

Both skills are diagnostics-only: no ban evasion, no rate-limit circumvention,
no secret exposure. Rate-limit waits computed by either skill must be honored.
