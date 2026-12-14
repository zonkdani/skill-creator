"""HTTP proxy handler: CONNECT tunnels and plain-HTTP forwarding."""

from __future__ import annotations

import asyncio
import base64
import logging
from typing import Tuple
from urllib.parse import urlsplit

from .acl import AccessControl
from .auth import Authenticator, parse_proxy_authorization
from .config import Config, UpstreamConfig
from .pool import ConnectionPool
from .relay import relay
from .upstream import UpstreamError, open_tunnel

log = logging.getLogger("proxy.http")

HOP_BY_HOP = {"proxy-authorization", "proxy-connection", "connection", "keep-alive",
              "proxy-authenticate", "te", "trailer", "transfer-encoding", "upgrade"}


class PeekReader:
    """Wraps a reader, replaying bytes that were already consumed."""

    def __init__(self, reader, leftover: bytes):
        self._reader = reader
        self._leftover = leftover

    async def read(self, n: int = -1) -> bytes:
        if self._leftover:
            if n is None or n < 0:
                data, self._leftover = self._leftover, b""
            else:
                data, self._leftover = self._leftover[:n], self._leftover[n:]
            return data
        return await self._reader.read(n)


async def read_head(reader, prefix: bytes = b"", max_bytes: int = 65536,
                    timeout: float = 15.0) -> Tuple[bytes, bytes]:
    """Read until end of HTTP head. Returns (head, leftover_body_bytes)."""
    buf = bytearray(prefix)
    while b"\r\n\r\n" not in buf:
        chunk = await asyncio.wait_for(reader.read(4096), timeout)
        if not chunk:
            raise ConnectionError("client closed before sending full headers")
        buf += chunk
        if len(buf) > max_bytes:
            raise ValueError("header block too large")
    head, _, leftover = bytes(buf).partition(b"\r\n\r\n")
    return head + b"\r\n\r\n", leftover


def parse_head(head: bytes) -> Tuple[str, str, str, dict]:
    text = head.split(b"\r\n\r\n", 1)[0].decode("latin-1")
    lines = text.split("\r\n")
    parts = lines[0].split(" ")
    if len(parts) != 3:
        raise ValueError("malformed request line")
    method, target, version = parts
    headers = {}
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()
    return method, target, version, headers


def _deny(writer, code: int, reason: str, extra: str = "") -> None:
    body = reason.encode()
    writer.write(
        f"HTTP/1.1 {code} {reason}\r\nContent-Type: text/plain\r\n"
        f"Content-Length: {len(body)}\r\nConnection: close\r\n{extra}\r\n".encode()
        + body
    )


async def handle_http(reader, writer, first_byte: bytes, cfg: Config,
                      auth: Authenticator, acl: AccessControl,
                      pool: ConnectionPool, client_ip: str) -> None:
    head, leftover = await read_head(reader, prefix=first_byte,
                                    max_bytes=cfg.max_header_bytes,
                                    timeout=cfg.handshake_timeout)
    method, target, version, headers = parse_head(head)
    log.info("%s %s from %s (%s)", method, target, client_ip, version)

    creds = parse_proxy_authorization(headers.get("proxy-authorization"))
    if not auth.check(creds[0] if creds else None, creds[1] if creds else None):
        _deny(writer, 407, "Proxy Authentication Required",
              extra='Proxy-Authenticate: Basic realm="proxy"\r\n')
        await writer.drain()
        return

    if method.upper() == "CONNECT":
        await _handle_connect(reader, writer, leftover, target, cfg, acl, client_ip)
    else:
        await _handle_forward(reader, writer, leftover, method, target, headers,
                              cfg, acl, pool, client_ip)


async def _handle_connect(reader, writer, leftover: bytes, target: str,
                          cfg: Config, acl: AccessControl, client_ip: str) -> None:
    host, sep, port_s = target.rpartition(":")
    if not sep or not host:
        _deny(writer, 400, "Bad Request")
        await writer.drain()
        return
    try:
        port = int(port_s)
    except ValueError:
        _deny(writer, 400, "Bad Request")
        await writer.drain()
        return
    allowed, reason = await acl.check(host, port)
    if not allowed:
        log.info("denied CONNECT %s:%s for %s: %s", host, port, client_ip, reason)
        _deny(writer, 403, "Forbidden")
        await writer.drain()
        return
    try:
        remote_reader, remote_writer = await open_tunnel(cfg, host, port)
    except UpstreamError as exc:
        log.warning("upstream error for %s:%s: %s", host, port, exc)
        _deny(writer, 502, "Bad Gateway")
        await writer.drain()
        return
    except (OSError, asyncio.TimeoutError) as exc:
        log.info("connect to %s:%s failed: %s", host, port, exc)
        _deny(writer, 502, "Bad Gateway")
        await writer.drain()
        return
    writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
    await writer.drain()
    await relay(PeekReader(reader, leftover), writer,
                remote_reader, remote_writer, cfg.idle_timeout)


async def _handle_forward(reader, writer, leftover: bytes, method: str, target: str,
                          headers: dict, cfg: Config, acl: AccessControl,
                          pool: ConnectionPool, client_ip: str) -> None:
    if target.startswith("http://"):
        parts = urlsplit(target)
        host = parts.hostname or ""
        port = parts.port or 80
        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query
    elif target.startswith("/"):
        host_header = headers.get("host", "")
        host, _, port_s = host_header.partition(":")
        port = int(port_s) if port_s.isdigit() else 80
        path = target
    else:
        _deny(writer, 400, "Bad Request")
        await writer.drain()
        return

    allowed, reason = await acl.check(host, port)
    if not allowed:
        log.info("denied %s http://%s:%s for %s: %s", method, host, port, client_ip, reason)
        _deny(writer, 403, "Forbidden")
        await writer.drain()
        return

    up = cfg.upstream
    if up is not None and up.scheme == "http":
        await _forward_via_http_upstream(writer, method, target, headers, leftover, up, cfg, pool)
    else:
        try:
            remote_reader, remote_writer = await open_tunnel(cfg, host, port)
        except (OSError, UpstreamError, asyncio.TimeoutError) as exc:
            log.info("forward to %s:%s failed: %s", host, port, exc)
            _deny(writer, 502, "Bad Gateway")
            await writer.drain()
            return
        out = bytearray(f"{method} {path} HTTP/1.1\r\n".encode())
        for k, v in headers.items():
            if k.lower() not in HOP_BY_HOP:
                out += f"{k}: {v}\r\n".encode("latin-1")
        out += b"Connection: close\r\n\r\n" + leftover
        remote_writer.write(bytes(out))
        await remote_writer.drain()
        await relay(PeekReader(reader, b""), writer, remote_reader, remote_writer,
                    cfg.idle_timeout)


async def _forward_via_http_upstream(writer, method: str, target: str, headers: dict,
                                     leftover: bytes, up: UpstreamConfig,
                                     cfg: Config, pool: ConnectionPool) -> None:
    """Forward a plain-HTTP request to an HTTP upstream in absolute-form,
    reusing pooled connections when possible."""
    key = ("http-upstream", up.host, up.port)
    conn = pool.get(key)
    if conn is None:
        try:
            r, w = await asyncio.wait_for(
                asyncio.open_connection(up.host, up.port), timeout=cfg.connect_timeout)
        except (OSError, asyncio.TimeoutError):
            _deny(writer, 502, "Bad Gateway")
            await writer.drain()
            return
        conn = (r, w)
    r, w = conn
    try:
        out = bytearray(f"{method} {target} HTTP/1.1\r\n".encode())
        for k, v in headers.items():
            if k.lower() not in HOP_BY_HOP:
                out += f"{k}: {v}\r\n".encode("latin-1")
        if up.username is not None:
            token = base64.b64encode(f"{up.username}:{up.password or ''}".encode()).decode("ascii")
            out += f"Proxy-Authorization: Basic {token}\r\n".encode()
        out += b"Connection: keep-alive\r\n\r\n" + leftover
        w.write(bytes(out))
        await w.drain()

        head, body = await _read_response(r, cfg.idle_timeout)
        if not head:
            raise ConnectionError("upstream closed connection")
        head_part, _, rest = head.partition(b"\r\n\r\n")
        resp_headers = {}
        for line in rest.split(b"\r\n"):
            if b":" in line:
                k, v = line.split(b":", 1)
                resp_headers[k.strip().lower()] = v.strip()
        reusable = b"close" not in resp_headers.get(b"connection", b"").lower()
        length = resp_headers.get(b"content-length")
        if length is not None and length.isdigit():
            need = int(length) - len(body)
            while need > 0:
                chunk = await asyncio.wait_for(r.read(min(65536, need)), cfg.idle_timeout)
                if not chunk:
                    reusable = False
                    break
                body += chunk
                need -= len(chunk)
        else:
            # chunked or close-delimited: stream until EOF, not reusable
            reusable = False
            while True:
                chunk = await asyncio.wait_for(r.read(65536), cfg.idle_timeout)
                if not chunk:
                    break
                body += chunk
        writer.write(head + body)
        await writer.drain()
        if reusable:
            pool.put(key, r, w)
        else:
            w.close()
    except (OSError, asyncio.TimeoutError, ConnectionError):
        try:
            w.close()
        except Exception:
            pass
        _deny(writer, 502, "Bad Gateway")
        await writer.drain()


async def _read_response(reader, timeout: float) -> Tuple[bytes, bytes]:
    """Read a response head plus whatever body bytes arrived with it."""
    buf = bytearray()
    while b"\r\n\r\n" not in buf:
        chunk = await asyncio.wait_for(reader.read(4096), timeout)
        if not chunk:
            break
        buf += chunk
    head, _, body = bytes(buf).partition(b"\r\n\r\n")
    return head + b"\r\n\r\n", body
