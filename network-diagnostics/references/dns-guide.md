# Interpreting DNS diagnostic output

Use this after running `scripts/dns_diag.py <domain>`.

## What the script compares

- **Local resolver**: `socket.getaddrinfo` results on this machine.
- **Public resolvers**: DNS-over-HTTPS answers from Cloudflare
  (`cloudflare-dns.com`) and Google (`dns.google`) for A, AAAA, MX, NS, TXT.

## How to read the results

- **Local resolves, public resolvers agree** → DNS is healthy; the problem is
  elsewhere (routing, HTTP, blocking).
- **Local fails or disagrees with public resolvers** → local resolver or
  hosts-file issue, stale cache, or DNS-level filtering on this network.
  Flushing the local cache or testing with a public resolver clarifies it.
- **Everyone (including public resolvers) returns NXDOMAIN / no answers** →
  the domain's records are missing or misconfigured at the authoritative
  nameservers; check the NS records and the registrar.
- **A records present but the site still fails** → the IP may be blocked,
  geo-restricted, or the server on that IP is down; continue with
  `scripts/http_probe.py` and `scripts/reputation.py`.
- **Status codes**: 0 = NOERROR, 2 = SERVFAIL, 3 = NXDOMAIN. SERVFAIL from
  public resolvers usually means DNSSEC or authoritative-server problems.

## Scope note

This skill inspects DNS answers; it never changes resolver configuration,
edits hosts files, or uses DNS to bypass filtering.
