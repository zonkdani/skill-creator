"""Integration and unit tests. All network tests run on 127.0.0.1 loopback only."""

import asyncio
import base64
import json
import socket
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from proxyserver.acl import AccessControl
from proxyserver.auth import Authenticator, hash_password, verify_password
from proxyserver.config import Config
from proxyserver.health import handle_health
from proxyserver.ipcheck import detect_public_ip, fetch
from proxyserver.pool import ConnectionPool
from proxyserver.ratelimit import ClientLimiter
from proxyserver.server import ProxyServer

USER = "alice"
PASSWORD = "s3cret-test-password"


def make_config(**overrides):
    cfg = Config(
        listen_host="127.0.0.1",
        listen_port=0,
        require_auth=True,
        users={USER: hash_password(PASSWORD)},
        block_private_destinations=False,  # tests target loopback
        rate_limit_per_minute=100000.0,
        rate_burst=10000.0,
        max_connections_per_client=1000,
        health_port=0,
        connect_timeout=5.0,
        handshake_timeout=5.0,
        idle_timeout=5.0,
    )
    for key, value in overrides.items():
        setattr(cfg, key, value)
    return cfg


async def start_echo_server():
    async def handle(reader, writer):
        try:
            while True:
                data = await reader.read(4096)
                if not data:
                    break
                writer.write(data)
                await writer.drain()
        except (ConnectionError, OSError):
            pass
        finally:
            writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    return server, server.sockets[0].getsockname()[1]


async def start_http_server(body=b"hello-from-origin"):
    payload = (b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\n"
               b"Content-Length: " + str(len(body)).encode() + b"\r\n"
               b"Connection: close\r\n\r\n" + body)

    async def handle(reader, writer):
        try:
            await reader.read(65536)
            writer.write(payload)
            await writer.drain()
        except (ConnectionError, OSError):
            pass
        finally:
            writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    return server, server.sockets[0].getsockname()[1]


def basic(user, password):
    return base64.b64encode(f"{user}:{password}".encode()).decode()


class ProxyTestCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.echo_server, self.echo_port = await start_echo_server()
        self.http_server, self.http_port = await start_http_server()
        self.cfg = make_config()
        self.proxy = ProxyServer(self.cfg)
        await self.proxy.start()
        self.proxy_port = self.proxy._servers[0].sockets[0].getsockname()[1]

    async def asyncTearDown(self):
        await self.proxy.close()
        self.echo_server.close()
        self.http_server.close()
        await self.echo_server.wait_closed()
        await self.http_server.wait_closed()

    async def open_proxy(self):
        return await asyncio.open_connection("127.0.0.1", self.proxy_port)

    # ---------- HTTP CONNECT ----------

    async def test_http_connect_success(self):
        reader, writer = await self.open_proxy()
        writer.write(f"CONNECT 127.0.0.1:{self.echo_port} HTTP/1.1\r\nHost: x\r\n"
                     f"Proxy-Authorization: Basic {basic(USER, PASSWORD)}\r\n\r\n".encode())
        await writer.drain()
        resp = await reader.readuntil(b"\r\n\r\n")
        self.assertIn(b"200", resp.split(b"\r\n")[0])
        writer.write(b"ping-through-tunnel")
        data = await reader.readexactly(len(b"ping-through-tunnel"))
        self.assertEqual(data, b"ping-through-tunnel")
        writer.close()

    async def test_http_connect_no_auth_returns_407(self):
        reader, writer = await self.open_proxy()
        writer.write(f"CONNECT 127.0.0.1:{self.echo_port} HTTP/1.1\r\nHost: x\r\n\r\n".encode())
        await writer.drain()
        resp = await reader.readuntil(b"\r\n\r\n")
        self.assertIn(b"407", resp.split(b"\r\n")[0])
        self.assertIn(b"Proxy-Authenticate", resp)
        writer.close()

    async def test_http_connect_wrong_password_returns_407(self):
        reader, writer = await self.open_proxy()
        writer.write(f"CONNECT 127.0.0.1:{self.echo_port} HTTP/1.1\r\nHost: x\r\n"
                     f"Proxy-Authorization: Basic {basic(USER, 'wrong')}\r\n\r\n".encode())
        await writer.drain()
        resp = await reader.readuntil(b"\r\n\r\n")
        self.assertIn(b"407", resp.split(b"\r\n")[0])
        writer.close()

    async def test_http_connect_denied_port_returns_403(self):
        self.proxy.acl.denied_ports.add(self.echo_port)
        reader, writer = await self.open_proxy()
        writer.write(f"CONNECT 127.0.0.1:{self.echo_port} HTTP/1.1\r\nHost: x\r\n"
                     f"Proxy-Authorization: Basic {basic(USER, PASSWORD)}\r\n\r\n".encode())
        await writer.drain()
        resp = await reader.readuntil(b"\r\n\r\n")
        self.assertIn(b"403", resp.split(b"\r\n")[0])
        writer.close()

    # ---------- plain HTTP forward ----------

    async def test_plain_http_forward(self):
        reader, writer = await self.open_proxy()
        target = f"http://127.0.0.1:{self.http_port}/some/path"
        writer.write(f"GET {target} HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                     f"Proxy-Authorization: Basic {basic(USER, PASSWORD)}\r\n\r\n".encode())
        await writer.drain()
        resp = await reader.read(-1)
        self.assertIn(b"200 OK", resp)
        self.assertTrue(resp.endswith(b"hello-from-origin"))
        writer.close()

    # ---------- SOCKS5 ----------

    async def socks5_connect(self, methods, auth_user=None, auth_pass=None,
                             host="127.0.0.1", port=None, atyp_addr=None):
        reader, writer = await self.open_proxy()
        writer.write(bytes([0x05, len(methods), *methods]))
        await writer.drain()
        resp = await reader.readexactly(2)
        if resp[1] == 0xFF:
            writer.close()
            return reader, writer, resp, None
        if resp[1] == 0x02:
            u = (auth_user or "").encode()
            p = (auth_pass or "").encode()
            writer.write(bytes([0x01, len(u)]) + u + bytes([len(p)]) + p)
            await writer.drain()
            auth_resp = await reader.readexactly(2)
            if auth_resp[1] != 0x00:
                writer.close()
                return reader, writer, resp, auth_resp
        addr = atyp_addr if atyp_addr is not None else socket.inet_aton(host)
        writer.write(bytes([0x05, 0x01, 0x00, 0x01]) + addr + struct.pack(">H", port))
        await writer.drain()
        reply = await reader.readexactly(10)
        return reader, writer, resp, reply

    async def test_socks5_connect_success(self):
        reader, writer, greet, reply = await self.socks5_connect(
            [0x02, 0x00], auth_user=USER, auth_pass=PASSWORD, port=self.echo_port)
        self.assertEqual(greet[1], 0x02)
        self.assertEqual(reply[1], 0x00)
        writer.write(b"socks5-ping")
        data = await reader.readexactly(len(b"socks5-ping"))
        self.assertEqual(data, b"socks5-ping")
        writer.close()

    async def test_socks5_bad_password_rejected(self):
        reader, writer, greet, auth_resp = await self.socks5_connect(
            [0x02], auth_user=USER, auth_pass="nope", port=self.echo_port)
        self.assertIsNotNone(auth_resp)
        self.assertEqual(auth_resp[1], 0x01)

    async def test_socks5_no_acceptable_methods(self):
        reader, writer = await self.open_proxy()
        writer.write(bytes([0x05, 0x01, 0x00]))  # offer only no-auth while auth required
        await writer.drain()
        resp = await reader.readexactly(2)
        self.assertEqual(resp, bytes([0x05, 0xFF]))
        writer.close()

    async def test_socks5_denied_destination(self):
        self.proxy.acl.denied_ports.add(self.echo_port)
        reader, writer, greet, reply = await self.socks5_connect(
            [0x02], auth_user=USER, auth_pass=PASSWORD, port=self.echo_port)
        self.assertEqual(reply[1], 0x02)  # connection not allowed by ruleset
        writer.close()

    # ---------- rate limiting ----------

    async def test_rate_limit_refuses_excess_connections(self):
        self.proxy.limiter = ClientLimiter(rate_per_minute=0.0, burst=2, max_connections=1000)
        accepted = 0
        for _ in range(6):
            reader, writer = await self.open_proxy()
            try:
                writer.write(b"\x05\x01\x00")
                await writer.drain()
                await asyncio.wait_for(reader.readexactly(2), 2.0)
                accepted += 1
            except (ConnectionError, OSError, asyncio.TimeoutError, asyncio.IncompleteReadError):
                pass
            writer.close()
        self.assertLessEqual(accepted, 2)
        self.assertGreaterEqual(self.proxy.stats["refused"], 4)

    # ---------- upstream chaining ----------

    async def test_upstream_chained_proxy(self):
        upstream_cfg = make_config(require_auth=False, users={})
        upstream = ProxyServer(upstream_cfg)
        await upstream.start()
        upstream_port = upstream._servers[0].sockets[0].getsockname()[1]
        try:
            from proxyserver.config import UpstreamConfig
            self.cfg.upstream = UpstreamConfig("http", "127.0.0.1", upstream_port)
            reader, writer = await self.open_proxy()
            writer.write(f"CONNECT 127.0.0.1:{self.echo_port} HTTP/1.1\r\nHost: x\r\n"
                         f"Proxy-Authorization: Basic {basic(USER, PASSWORD)}\r\n\r\n".encode())
            await writer.drain()
            resp = await reader.readuntil(b"\r\n\r\n")
            self.assertIn(b"200", resp.split(b"\r\n")[0])
            writer.write(b"via-upstream")
            data = await reader.readexactly(len(b"via-upstream"))
            self.assertEqual(data, b"via-upstream")
            writer.close()
            self.assertGreaterEqual(upstream.stats["connections"], 1)
        finally:
            await upstream.close()

    # ---------- health endpoint ----------

    async def test_health_endpoints(self):
        cfg = make_config(health_port=0)
        proxy = ProxyServer(cfg)
        await proxy.start()
        health = await asyncio.start_server(
            lambda r, w: handle_health(r, w, cfg), "127.0.0.1", 0)
        hport = health.sockets[0].getsockname()[1]
        try:
            reader, writer = await asyncio.open_connection("127.0.0.1", hport)
            writer.write(b"GET /healthz HTTP/1.1\r\nHost: x\r\n\r\n")
            await writer.drain()
            resp = await reader.read(-1)
            self.assertIn(b"200", resp.split(b"\r\n")[0])
            self.assertIn(b'"ok"', resp)
            writer.close()

            reader, writer = await asyncio.open_connection("127.0.0.1", hport)
            writer.write(b"GET /readyz HTTP/1.1\r\nHost: x\r\n\r\n")
            await writer.drain()
            resp = await reader.read(-1)
            self.assertIn(b"200", resp.split(b"\r\n")[0])
            self.assertIn(b'"upstream_configured": false', resp)
            writer.close()
        finally:
            health.close()
            await health.wait_closed()
            await proxy.close()

    # ---------- ipcheck against a LOCAL echo server (no external network) ----------

    async def test_ipcheck_against_local_echo(self):
        # 203.0.113.7 is TEST-NET-3 (RFC 5737) documentation space, served by a
        # local server purely to exercise the code path; it is not a real IP claim.
        fake = b"203.0.113.7"
        server = await asyncio.start_server(
            lambda r, w: _serve_const(r, w, fake), "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        try:
            direct = await fetch(f"http://127.0.0.1:{port}/ip", timeout=5.0)
            self.assertEqual(direct, fake.decode())
            via = await detect_public_ip(
                proxy=("127.0.0.1", self.proxy_port),
                proxy_auth=(USER, PASSWORD),
                echo_urls=(f"http://127.0.0.1:{port}/ip",), timeout=5.0)
            self.assertEqual(via, fake.decode())
        finally:
            server.close()
            await server.wait_closed()

    async def test_ipcheck_reports_failure_instead_of_fabricating(self):
        with self.assertRaises(RuntimeError) as ctx:
            await detect_public_ip(echo_urls=("http://127.0.0.1:1/",), timeout=2.0)
        self.assertIn("could not detect public IP", str(ctx.exception))


class UnitTests(unittest.TestCase):
    def test_password_hash_roundtrip(self):
        h = hash_password("hunter2")
        self.assertTrue(verify_password(h, "hunter2"))
        self.assertFalse(verify_password(h, "hunter3"))
        self.assertFalse(verify_password("garbage", "hunter2"))

    def test_authenticator_require_auth(self):
        auth = Authenticator({USER: hash_password(PASSWORD)}, require_auth=True)
        self.assertTrue(auth.check(USER, PASSWORD))
        self.assertFalse(auth.check(USER, "bad"))
        self.assertFalse(auth.check("nobody", PASSWORD))
        self.assertFalse(auth.check(None, None))
        open_auth = Authenticator({}, require_auth=False)
        self.assertTrue(open_auth.check(None, None))

    def test_acl_blocks_private_by_default(self):
        acl = AccessControl(block_private=True)
        allowed, _ = asyncio_run(acl.check("127.0.0.1", 80))
        self.assertFalse(allowed)
        allowed, _ = asyncio_run(acl.check("10.1.2.3", 80))
        self.assertFalse(allowed)
        allowed, _ = asyncio_run(acl.check("192.168.1.1", 443))
        self.assertFalse(allowed)
        acl2 = AccessControl(block_private=False)
        allowed, _ = asyncio_run(acl2.check("127.0.0.1", 80))
        self.assertTrue(allowed)

    def test_acl_ports_and_domains(self):
        acl = AccessControl(allowed_ports=[80, 443], denied_domains=["evil.example"],
                            block_private=False)
        ok, _ = asyncio_run(acl.check("example.com", 443))
        self.assertTrue(ok)
        ok, _ = asyncio_run(acl.check("example.com", 22))
        self.assertFalse(ok)
        ok, _ = asyncio_run(acl.check("www.evil.example", 80))
        self.assertFalse(ok)

    def test_token_bucket(self):
        limiter = ClientLimiter(rate_per_minute=0.0, burst=3, max_connections=10)
        self.assertTrue(limiter.acquire("1.1.1.1"))
        self.assertTrue(limiter.acquire("1.1.1.1"))
        self.assertTrue(limiter.acquire("1.1.1.1"))
        self.assertFalse(limiter.acquire("1.1.1.1"))
        limiter.release("1.1.1.1")
        limiter2 = ClientLimiter(rate_per_minute=0.0, burst=1, max_connections=1)
        self.assertTrue(limiter2.acquire("2.2.2.2"))
        self.assertFalse(limiter2.acquire("2.2.2.2"))  # conn cap hit even after release logic


async def _serve_const(reader, writer, payload: bytes):
    try:
        await reader.read(65536)
        body = (b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nContent-Length: "
                + str(len(payload)).encode() + b"\r\nConnection: close\r\n\r\n" + payload)
        writer.write(body)
        await writer.drain()
    except (ConnectionError, OSError):
        pass
    finally:
        writer.close()


def asyncio_run(coro):
    return asyncio.run(coro)


if __name__ == "__main__":
    unittest.main()
