"""Asyncio server: protocol sniffing, per-client limits, health endpoint."""

from __future__ import annotations

import asyncio
import logging

from .acl import AccessControl
from .auth import Authenticator
from .config import Config
from .health import handle_health
from .http_handler import handle_http
from .pool import ConnectionPool
from .ratelimit import ClientLimiter
from .socks5_handler import handle_socks5

log = logging.getLogger("proxy.server")


class ProxyServer:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.auth = Authenticator(cfg.users, cfg.require_auth)
        self.acl = AccessControl(
            allowed_ports=cfg.allowed_ports,
            denied_ports=cfg.denied_ports,
            allowed_domains=cfg.allowed_domains,
            denied_domains=cfg.denied_domains,
            block_private=cfg.block_private_destinations,
        )
        self.limiter = ClientLimiter(
            cfg.rate_limit_per_minute, cfg.rate_burst, cfg.max_connections_per_client
        )
        self.pool = ConnectionPool(cfg.pool_max_size, cfg.pool_idle_timeout)
        self.stats = {"connections": 0, "refused": 0, "http": 0, "socks5": 0}
        self._servers = []

    async def start(self) -> None:
        main = await asyncio.start_server(self._handle_client,
                                          self.cfg.listen_host, self.cfg.listen_port)
        self._servers.append(main)
        port = main.sockets[0].getsockname()[1]
        log.info("proxy listening on %s:%s (auth=%s, upstream=%s)",
                 self.cfg.listen_host, port, self.cfg.require_auth,
                 self.cfg.upstream.scheme if self.cfg.upstream else "none")
        if self.cfg.health_port:
            health = await asyncio.start_server(
                lambda r, w: handle_health(r, w, self.cfg),
                self.cfg.health_host, self.cfg.health_port)
            self._servers.append(health)
            hport = health.sockets[0].getsockname()[1]
            log.info("health endpoint on %s:%s (/healthz, /readyz)",
                     self.cfg.health_host, hport)

    async def _handle_client(self, reader, writer) -> None:
        peer = writer.get_extra_info("peername")
        client_ip = peer[0] if peer else "unknown"
        if not self.limiter.acquire(client_ip):
            self.stats["refused"] += 1
            log.info("refused connection from %s (rate/connection limit)", client_ip)
            writer.close()
            return
        self.stats["connections"] += 1
        try:
            first = await asyncio.wait_for(reader.readexactly(1), self.cfg.handshake_timeout)
            if first == b"\x05":
                self.stats["socks5"] += 1
                await handle_socks5(reader, writer, first, self.cfg, self.auth, self.acl, client_ip)
            else:
                self.stats["http"] += 1
                await handle_http(reader, writer, first, self.cfg, self.auth,
                                  self.acl, self.pool, client_ip)
        except (asyncio.TimeoutError, ConnectionError, OSError, asyncio.IncompleteReadError):
            pass
        except Exception:
            log.exception("error handling client %s", client_ip)
        finally:
            self.limiter.release(client_ip)
            try:
                writer.close()
            except Exception:
                pass

    async def run(self) -> None:
        await self.start()
        async with asyncio.TaskGroup() if hasattr(asyncio, "TaskGroup") else _NullCtx():
            for server in self._servers:
                server.start_serving()
            await asyncio.Event().wait()

    async def close(self) -> None:
        self.pool.close_all()
        for server in self._servers:
            server.close()
            await server.wait_closed()


class _NullCtx:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False
