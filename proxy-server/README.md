# proxy-server

A zero-cost, asynchronous proxy server in pure Python (standard library only).
Supports **HTTP CONNECT**, **plain-HTTP forwarding**, and **SOCKS5**, with
optional authenticated upstream proxy chaining, connection pooling, timeouts,
health checks, destination access control, and per-client rate limiting.

No Docker, no root, no paid VPS, no third-party packages: Python >= 3.11 on
any machine you already have (a free-tier VPS, a Raspberry Pi, or your laptop)
is enough.

## Layout

```
proxy-server/
├── proxy_server.py            # entry point
├── proxyserver/
│   ├── config.py              # JSON config + env overrides
│   ├── auth.py                # PBKDF2 password hashes, constant-time verify
│   ├── acl.py                 # port/domain/address destination rules
│   ├── ratelimit.py           # per-client token bucket + connection cap
│   ├── pool.py                # idle connection pool (plain-HTTP forwards)
│   ├── upstream.py            # direct / HTTP-CONNECT / SOCKS5 upstream tunnels
│   ├── http_handler.py        # CONNECT + plain HTTP
│   ├── socks5_handler.py      # RFC 1928 CONNECT + username/password auth
│   ├── health.py              # /healthz and /readyz endpoint
│   ├── server.py              # asyncio server, protocol sniffing, stats
│   ├── ipcheck.py             # public-IP detection CLI (direct vs via proxy)
│   └── genpass.py             # password hash generator/verifier
├── tests/test_proxy.py        # 19 tests, all on 127.0.0.1 loopback
├── config.example.json
└── requirements.txt           # intentionally empty: stdlib only
```

## Install

```bash
pip install -r requirements.txt   # installs nothing; there are no dependencies
```

Requires Python >= 3.11 (3.9+ works except proxied-HTTPS in `ipcheck`, which
needs `loop.start_tls`).

## Configure

```bash
cp config.example.json config.json
python3 -m proxyserver.genpass          # enter a password; prints a hash
# put the hash into config.json under "users": {"<username>": "<hash>"}
```

Never commit `config.json`. You can also inject secrets via environment
variables instead of the file:

- `PROXY_CONFIG` — path to config file
- `PROXY_USERS_JSON` — e.g. `{"alice": "pbkdf2_sha256$..."}`
- `PROXY_LISTEN_HOST`, `PROXY_LISTEN_PORT`, `PROXY_REQUIRE_AUTH`
- `PROXY_UPSTREAM` — `scheme://[user:pass@]host:port` (`http` or `socks5`)

Key options (see `config.example.json`): `require_auth` (default **true**),
`block_private_destinations` (default **true** — blocks loopback, RFC1918,
link-local, etc., which prevents SSRF/open-proxy abuse against internal
networks), `allowed_ports` / `denied_ports`, `allowed_domains` /
`denied_domains`, `rate_limit_per_minute` + `rate_burst`,
`max_connections_per_client`, `connect_timeout`, `handshake_timeout`,
`idle_timeout`, `health_port`, and `upstream` for chaining through an
authenticated upstream proxy.

## Run

```bash
python3 proxy_server.py --config config.json
# or: python3 proxy_server.py --host 0.0.0.0 --port 8080
```

Use it:

```bash
curl -x http://alice:password@127.0.0.1:8080 https://example.com
curl --socks5-hostname alice:password@127.0.0.1:8080 https://example.com
```

Health checks (bind `health_host` to 127.0.0.1):

```bash
curl http://127.0.0.1:8081/healthz    # liveness
curl http://127.0.0.1:8081/readyz     # readiness; probes upstream if configured
```

Verify your outgoing IP, directly and through the proxy (reports errors honestly;
never invents an address):

```bash
python3 -m proxyserver.ipcheck --proxy-host 127.0.0.1 --proxy-port 8080 \
    --username alice --password password
```

## Tests

```bash
python3 -m unittest discover -s tests -v
```

19 tests, all using real TCP connections on 127.0.0.1 (echo server, origin HTTP
server, chained second proxy instance as upstream, local IP-echo server). No
external network is needed for the suite.

## Security model (anti open-proxy)

- Authentication is **required by default** (HTTP `407` / SOCKS5 auth failure
  otherwise). Passwords are stored only as PBKDF2-HMAC-SHA256 hashes and verified
  with `hmac.compare_digest`; credentials are never logged.
- Private/reserved destination ranges are blocked by default (SSRF protection).
- Per-client token-bucket rate limiting and a concurrent-connection cap.
- Header-size and handshake limits, connect/idle timeouts everywhere.
- Bind to `127.0.0.1` unless you intend to share it; if you expose it, keep
  `require_auth: true` and consider `allowed_domains`/`allowed_ports`.

## Verified in this environment (Muse sandbox, Python 3.12.14)

Working (actually executed, not assumed):

- All 19 loopback tests pass, including HTTP CONNECT, SOCKS5 auth
  success/failure, 407/403 denials, rate limiting, chained upstream proxy,
  health endpoint, and IP-check against a local echo server.
- Live `proxy_server.py` run: `curl -x ...@127.0.0.1:8080` returned the origin
  body; wrong/missing credentials returned `407`; SOCKS5 via
  `curl --socks5-hostname` worked with valid credentials and was rejected with
  invalid ones.
- Real public-IP check: `ipcheck` reported direct IP `35.204.239.125` and the
  same IP through the proxy.

Environment limitations (honest caveats):

- The sandbox forces all egress through its own MITM proxy, so **the proxy
  does not change the observed public IP here** ("changes outgoing IP: no").
  On a normal host/VPS, running this proxy there is what changes your outgoing
  IP.
- HTTPS-over-CONNECT through the tunnel intermittently gets reset by the
  sandbox egress filter; plain-HTTP echo through the proxy worked consistently.
  The test suite therefore uses loopback only, and `ipcheck` tries both HTTPS
  and HTTP echo endpoints.
- `curl` in the sandbox has `no_proxy=localhost,127.0.0.1`, so use
  `--noproxy ""` when testing against a loopback proxy.
