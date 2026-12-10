# Browser and network error interpretation

Use with `scripts/error_classifier.py`.

## Common browser error strings

| Error | Category | Meaning | Recovery |
| ----- | -------- | ------- | -------- |
| `ERR_NAME_NOT_RESOLVED` | DNS | Domain did not resolve | Check spelling; compare local vs public DNS (network-diagnostics) |
| `ERR_CONNECTION_REFUSED` | Connection | Host refused the connection | Service down or wrong port; verify URL; retry later |
| `ERR_CONNECTION_TIMED_OUT` | Timeout | No response in time | Check local connectivity; run stability probes; backoff retry |
| `ERR_CONNECTION_RESET` | Connection | Peer reset the connection | Usually transient; capped backoff retry; then stability check |
| `ERR_TLS` / `ERR_SSL_PROTOCOL_ERROR` | TLS | Handshake failure | Check system clock; never weaken local TLS settings |
| `ERR_TOO_MANY_REDIRECTS` | Redirect loop | Redirect cycle | Inspect `Location` chain; likely server misconfiguration |
| `ERR_EMPTY_RESPONSE` | Server | Empty reply | Origin overload; backoff retry |
| `ERR_INTERNET_DISCONNECTED` | Offline | No local connectivity | Fix local network first |

## HTTP status recovery

- **401** → session expired: re-authenticate via the normal login flow.
- **403** → blocked: respect it; check IP reputation (optional network-diagnostics); contact site owner. Never bypass.
- **429** → rate limited: honor `Retry-After` / `X-RateLimit-*`; wait and slow down.
- **5xx** → server-side: capped retries with exponential backoff (max 3), then check if the outage is general.

## Retry policy

Max 3 retries, exponential backoff (base 1s, then 2s, 4s), jitter optional.
Stop immediately on 429 and wait the indicated time. Never hammer a server.
