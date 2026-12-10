# Interpreting HTTP status codes and headers

Use this after running `scripts/http_probe.py <url>`.

## Classification table

| Status | Meaning | Typical cause | Recommended action |
| ------ | ------- | ------------- | ------------------ |
| 2xx | Success | — | None |
| 3xx | Redirect | Moved content, HTTP→HTTPS upgrade | Follow the `Location` header once; note it |
| 401 | Authentication required | Missing/invalid credentials | Authenticate properly; do not brute force |
| 403 | Forbidden | IP ban, geo-block, WAF rule, missing permissions | Check IP reputation, compare from another vantage point; if banned, respect the ban and contact the site owner |
| 404 | Not found | Wrong URL or removed resource | Verify the URL |
| 429 | Too many requests | Rate limit exceeded | Honor `Retry-After` / `X-RateLimit-*`; use `scripts/rate_limit.py` to compute the wait |
| 5xx | Server error | Origin overload or outage | Retry later with backoff; check whether the outage is general |

## Headers that matter

- `Retry-After` (with 429/503): seconds to wait before the next request.
- `X-RateLimit-Limit` / `X-RateLimit-Remaining` / `X-RateLimit-Reset`: quota and
  reset epoch. When remaining is 0, wait until reset.
- `Server` / `Via` / `CF-Cache-Status` / `CF-Ray`: identify the server stack
  and whether a CDN (e.g. Cloudflare) answered — a CDN edge 403 often means a
  WAF rule, not the origin server.
- `Location` (with 3xx): where the redirect points.

## 403 vs 429 — the key distinction

- **403** is an authorization/refusal decision: "you may not have this."
  It is usually persistent until the underlying cause (IP reputation, geo,
  WAF rule) changes. Retrying immediately rarely helps.
- **429** is a pacing decision: "you may have this, but not right now."
  It is transient by design; the compliant response is to wait the indicated
  time and slow down.

Never treat either as something to route around. If a block is mistaken, the
correct channel is the site owner's appeal/support process.
