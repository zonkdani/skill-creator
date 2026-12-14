"""SOCKS5 (RFC 1928) handler: CONNECT only, with optional username/password auth."""

from __future__ import annotations

import asyncio
import logging
import socket
import struct

from .acl import AccessControl
from .auth import Authenticator
from .config import Config
from .relay import relay
from .upstream import UpstreamError, open_tunnel

log = logging.getLogger("proxy.socks5")

REPLY_CODES = {
    "ok": 0x00, "general_failure": 0x01, "not_allowed": 0x02, "net_unreachable": 0x03,
    "host_unreachable": 0x04, "conn_refused": 0x05, "ttl_expired": 0x06,
    "cmd_not_supported": 0x07, "addr_not_supported": 0x08,
}


async def _readexactly(reader, n, timeout):
    return await asyncio.wait_for(reader.readexactly(n), timeout)


async def _reply(writer, code: int, atyp: int = 0x01, addr: bytes = b"\x00\x00\x00\x00",
                 port: int = 0) -> None:
    writer.write(bytes([0x05, code, 0x00, atyp]) + addr + struct.pack(">H", port))
    await writer.drain()


async def handle_socks5(reader, writer, first_byte: bytes, cfg: Config,
                       auth: Authenticator, acl: AccessControl, client_ip: str) -> None:
    timeout = cfg.handshake_timeout
    try:
        head = first_byte + await _readexactly(reader, 1, timeout)
        if head[0] != 0x05:
            return
        nmethods = head[1]
        methods = await _readexactly(reader, nmethods, timeout)

        wants_auth = cfg.require_auth and bool(cfg.users)
        if wants_auth:
            if 0x02 not in methods:
                writer.write(bytes([0x05, 0xFF]))
                await writer.drain()
                return
            writer.write(bytes([0x05, 0x02]))
            await writer.drain()
            ver = await _readexactly(reader, 1, timeout)
            if ver[0] != 0x01:
                return
            ulen = (await _readexactly(reader, 1, timeout))[0]
            uname = (await _readexactly(reader, ulen, timeout)).decode("utf-8", "replace")
            plen = (await _readexactly(reader, 1, timeout))[0]
            passwd = (await _readexactly(reader, plen, timeout)).decode("utf-8", "replace")
            if not auth.check(uname, passwd):
                writer.write(bytes([0x01, 0x01]))
                await writer.drain()
                log.info("socks5 auth failed for user %r from %s", uname, client_ip)
                return
            writer.write(bytes([0x01, 0x00]))
            await writer.drain()
        else:
            if 0x00 not in methods:
                writer.write(bytes([0x05, 0xFF]))
                await writer.drain()
                return
            writer.write(bytes([0x05, 0x00]))
            await writer.drain()

        req = await _readexactly(reader, 4, timeout)
        if req[0] != 0x05:
            return
        cmd, atyp = req[1], req[3]
        if cmd != 0x01:
            await _reply(writer, REPLY_CODES["cmd_not_supported"])
            return
        if atyp == 0x01:
            raw = await _readexactly(reader, 4, timeout)
            host = socket.inet_ntop(socket.AF_INET, raw)
        elif atyp == 0x04:
            raw = await _readexactly(reader, 16, timeout)
            host = socket.inet_ntop(socket.AF_INET6, raw)
        elif atyp == 0x03:
            ln = (await _readexactly(reader, 1, timeout))[0]
            host = (await _readexactly(reader, ln, timeout)).decode("idna", "replace")
        else:
            await _reply(writer, REPLY_CODES["addr_not_supported"])
            return
        port = struct.unpack(">H", await _readexactly(reader, 2, timeout))[0]

        allowed, reason = await acl.check(host, port)
        if not allowed:
            log.info("denied socks5 CONNECT %s:%s for %s: %s", host, port, client_ip, reason)
            await _reply(writer, REPLY_CODES["not_allowed"])
            return
        try:
            remote_reader, remote_writer = await open_tunnel(cfg, host, port)
        except UpstreamError:
            await _reply(writer, REPLY_CODES["general_failure"])
            return
        except (OSError, asyncio.TimeoutError):
            await _reply(writer, REPLY_CODES["host_unreachable"])
            return
        await _reply(writer, REPLY_CODES["ok"])
        await relay(reader, writer, remote_reader, remote_writer, cfg.idle_timeout)
    except (asyncio.TimeoutError, ConnectionError, OSError, asyncio.IncompleteReadError):
        pass
