"""Detect the public outgoing IP, directly and through the proxy.

Never fabricates a result: if no echo endpoint answers, the error is reported
and the command exits non-zero.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import logging
import ssl
from typing import Optional, Tuple
from urllib.parse import urlsplit

log = logging.getLogger("proxy.ipcheck")

DEFAULT_ECHO_URLS = (
    "https://api.ipify.org",
    "http://api.ipify.org",
    "https://icanhazip.com",
    "http://icanhazip.com",
    "https://ifconfig.me/ip",
    "http://ifconfig.me/ip",
)


async def fetch(url: str, timeout: float = 10.0,
                proxy: Optional[Tuple[str, int]] = None,
                proxy_auth: Optional[Tuple[str, str]] = None) -> str:
    """GET a URL and return the response body as text. Raises on any failure."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(f"unsupported URL: {url}")
    host = parts.hostname
    port = parts.port or (443 if parts.scheme == "https" else 80)
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query

    if proxy is None:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port, ssl=_ssl_ctx(parts.scheme)), timeout)
    else:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(proxy[0], proxy[1]), timeout)
        auth = ""
        if proxy_auth:
            token = base64.b64encode(
                f"{proxy_auth[0]}:{proxy_auth[1]}".encode()).decode("ascii")
            auth = f"Proxy-Authorization: Basic {token}\r\n"
        writer.write(f"CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\n"
                     f"{auth}\r\n".encode())
        await writer.drain()
        status = await asyncio.wait_for(reader.readline(), timeout)
        code = int(status.split()[1]) if len(status.split()) > 1 else 0
        while True:
            line = await asyncio.wait_for(reader.readline(), timeout)
            if line in (b"\r\n", b"\n", b""):
                break
        if code != 200:
            writer.close()
            raise ConnectionError(f"proxy CONNECT to {host}:{port} returned {code}")
        if parts.scheme == "https":
            loop = asyncio.get_event_loop()
            if not hasattr(loop, "start_tls"):
                writer.close()
                raise RuntimeError("proxied HTTPS needs Python >= 3.11 (loop.start_tls)")
            transport = getattr(writer, "_transport", None) or writer.get_extra_info("transport")
            protocol = getattr(writer, "_protocol", None) or writer.get_extra_info("protocol")
            if transport is None:
                writer.close()
                raise RuntimeError("cannot access stream transport for TLS upgrade")
            new_transport = await loop.start_tls(
                transport, protocol, _ssl_ctx("https"), server_hostname=host)
            writer = asyncio.StreamWriter(new_transport, protocol, reader, loop)

    request = (f"GET {path} HTTP/1.1\r\nHost: {host}\r\nUser-Agent: ipcheck/1.0\r\n"
               f"Connection: close\r\n\r\n")
    writer.write(request.encode())
    await writer.drain()
    raw = b""
    while True:
        chunk = await asyncio.wait_for(reader.read(65536), timeout)
        if not chunk:
            break
        raw += chunk
    writer.close()
    head, _, body = raw.partition(b"\r\n\r\n")
    if not head.startswith(b"HTTP/1.") or b" 200 " not in head.split(b"\r\n", 1)[0]:
        raise ConnectionError(f"unexpected response from {url}: {head[:80]!r}")
    text = body.decode("utf-8", "replace").strip()
    if not text:
        raise ConnectionError(f"empty body from {url}")
    return text


def _ssl_ctx(scheme: str):
    if scheme == "https":
        return ssl.create_default_context()
    return None


async def detect_public_ip(proxy: Optional[Tuple[str, int]] = None,
                           proxy_auth: Optional[Tuple[str, str]] = None,
                           echo_urls=DEFAULT_ECHO_URLS, timeout: float = 10.0) -> str:
    """Return the public IP seen by an echo service. Raises if all fail."""
    errors = []
    for url in echo_urls:
        try:
            return await fetch(url, timeout=timeout, proxy=proxy, proxy_auth=proxy_auth)
        except Exception as exc:
            errors.append(f"{url}: {exc}")
    raise RuntimeError("could not detect public IP; all echo endpoints failed: "
                       + "; ".join(errors))


async def _amain(args) -> int:
    proxy = (args.proxy_host, args.proxy_port) if args.proxy_host else None
    auth = (args.username, args.password) if args.username else None
    print("Detecting public IP directly (no proxy)...")
    try:
        direct = await detect_public_ip(proxy=None, echo_urls=tuple(args.echo_url),
                                       timeout=args.timeout)
        print(f"  direct IP:  {direct}")
    except Exception as exc:
        direct = None
        print(f"  direct IP:  ERROR ({exc})")
    print("Detecting public IP through the proxy...")
    if proxy is None:
        print("  via proxy:  skipped (no --proxy-host given)")
        via = None
    else:
        try:
            via = await detect_public_ip(proxy=proxy, proxy_auth=auth,
                                         echo_urls=tuple(args.echo_url),
                                         timeout=args.timeout)
            print(f"  via proxy:  {via}")
        except Exception as exc:
            via = None
            print(f"  via proxy:  ERROR ({exc})")
    if direct and via:
        print(f"  proxy changes outgoing IP: {'yes' if direct != via else 'no'}")
        return 0
    print("  result: INCONCLUSIVE - one or both lookups failed; no IP is asserted.")
    return 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify which public IP your traffic exits with, directly and via the proxy.")
    parser.add_argument("--proxy-host", default=None)
    parser.add_argument("--proxy-port", type=int, default=8080)
    parser.add_argument("--username", default=None, help="proxy auth username")
    parser.add_argument("--password", default=None, help="proxy auth password")
    parser.add_argument("--echo-url", action="append", default=None,
                        help="IP echo URL (repeatable; defaults to public echo services)")
    parser.add_argument("--timeout", type=float, default=10.0)
    args = parser.parse_args(argv)
    if args.echo_url is None:
        args.echo_url = list(DEFAULT_ECHO_URLS)
    logging.basicConfig(level=logging.WARNING)
    return asyncio.run(_amain(args))


if __name__ == "__main__":
    raise SystemExit(main())
