"""Opening tunneled connections: direct, or via an authenticated upstream proxy."""

from __future__ import annotations

import asyncio
import base64
import socket
import struct
from typing import Tuple

from .config import Config


class UpstreamError(Exception):
    pass


def _encode_socks5_addr(host: str) -> bytes:
    try:
        return b"\x01" + socket.inet_pton(socket.AF_INET, host)
    except OSError:
        pass
    try:
        return b"\x04" + socket.inet_pton(socket.AF_INET6, host)
    except OSError:
        pass
    encoded = host.encode("idna" if not host.isascii() else "ascii")
    if len(encoded) > 255:
        raise UpstreamError("destination host name too long")
    return b"\x03" + bytes([len(encoded)]) + encoded


async def open_tunnel(cfg: Config, host: str, port: int) -> Tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    """Open a connection to host:port, directly or through the configured upstream."""
    if cfg.upstream is None:
        return await asyncio.wait_for(
            asyncio.open_connection(host, port), timeout=cfg.connect_timeout
        )
    up = cfg.upstream
    reader, writer = await asyncio.wait_for(
        asyncio.open_connection(up.host, up.port), timeout=cfg.connect_timeout
    )
    try:
        if up.scheme == "http":
            await _http_upstream_connect(reader, writer, up, host, port, cfg.handshake_timeout)
        else:
            await _socks5_upstream_connect(reader, writer, up, host, port, cfg.handshake_timeout)
    except Exception:
        try:
            writer.close()
        except Exception:
            pass
        raise
    return reader, writer


async def _http_upstream_connect(reader, writer, up, host, port, timeout) -> None:
    auth = ""
    if up.username is not None:
        token = base64.b64encode(f"{up.username}:{up.password or ''}".encode()).decode("ascii")
        auth = f"Proxy-Authorization: Basic {token}\r\n"
    request = (
        f"CONNECT {host}:{port} HTTP/1.1\r\n"
        f"Host: {host}:{port}\r\n"
        f"{auth}"
        f"\r\n"
    )
    writer.write(request.encode("ascii"))
    await writer.drain()
    status = await asyncio.wait_for(reader.readline(), timeout)
    parts = status.split(None, 2)
    if len(parts) < 2 or not parts[1].isdigit():
        raise UpstreamError(f"malformed upstream status line: {status!r}")
    code = int(parts[1])
    while True:  # consume response headers
        line = await asyncio.wait_for(reader.readline(), timeout)
        if line in (b"\r\n", b"\n", b""):
            break
    if code != 200:
        raise UpstreamError(f"upstream CONNECT failed with status {code}")


async def _socks5_upstream_connect(reader, writer, up, host, port, timeout) -> None:
    async def readexactly(n):
        return await asyncio.wait_for(reader.readexactly(n), timeout)

    if up.username is not None:
        writer.write(bytes([0x05, 0x01, 0x02]))
    else:
        writer.write(bytes([0x05, 0x01, 0x00]))
    await writer.drain()
    resp = await readexactly(2)
    if resp[0] != 0x05 or resp[1] == 0xFF:
        raise UpstreamError("upstream rejected all authentication methods")
    if resp[1] == 0x02:
        uname = (up.username or "").encode()
        passwd = (up.password or "").encode()
        if len(uname) > 255 or len(passwd) > 255:
            raise UpstreamError("upstream credentials too long")
        writer.write(bytes([0x01, len(uname)]) + uname + bytes([len(passwd)]) + passwd)
        await writer.drain()
        auth_resp = await readexactly(2)
        if auth_resp[1] != 0x00:
            raise UpstreamError("upstream SOCKS5 authentication failed")
    elif resp[1] != 0x00:
        raise UpstreamError(f"upstream selected unsupported method 0x{resp[1]:02x}")

    writer.write(bytes([0x05, 0x01, 0x00]) + _encode_socks5_addr(host) + struct.pack(">H", port))
    await writer.drain()
    head = await readexactly(4)
    if head[1] != 0x00:
        raise UpstreamError(f"upstream SOCKS5 CONNECT failed with code 0x{head[1]:02x}")
    atyp = head[3]
    if atyp == 0x01:
        await readexactly(4 + 2)
    elif atyp == 0x04:
        await readexactly(16 + 2)
    elif atyp == 0x03:
        ln = (await readexactly(1))[0]
        await readexactly(ln + 2)
    else:
        raise UpstreamError(f"upstream returned unknown address type 0x{atyp:02x}")
