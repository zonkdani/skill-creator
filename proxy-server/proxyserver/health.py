"""Health-check endpoint: /healthz (liveness) and /readyz (upstream probe)."""

from __future__ import annotations

import asyncio
import json
import logging

from .config import Config
from .upstream import open_tunnel

log = logging.getLogger("proxy.health")


async def _probe_upstream(cfg: Config) -> bool:
    if cfg.upstream is None:
        return True
    host, _, port_s = cfg.probe_target.rpartition(":")
    port = int(port_s) if port_s.isdigit() else 80
    try:
        reader, writer = await open_tunnel(cfg, host, port)
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        return True
    except Exception as exc:
        log.warning("upstream probe failed: %s", exc)
        return False


async def handle_health(reader, writer, cfg: Config) -> None:
    try:
        request = await asyncio.wait_for(reader.read(8192), 5.0)
        line = request.split(b"\r\n", 1)[0].decode("latin-1")
        parts = line.split(" ")
        path = parts[1] if len(parts) > 1 else "/"
        if path == "/healthz":
            status, payload = 200, {"status": "ok"}
        elif path == "/readyz":
            ok = await _probe_upstream(cfg)
            status = 200 if ok else 503
            payload = {"status": "ready" if ok else "upstream unavailable",
                       "upstream_configured": cfg.upstream is not None}
        else:
            status, payload = 404, {"error": "not found"}
        body = json.dumps(payload).encode()
        writer.write(
            f"HTTP/1.1 {status} {'OK' if status == 200 else 'ERR'}\r\n"
            f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n"
            f"Connection: close\r\n\r\n".encode() + body
        )
        await writer.drain()
    except (asyncio.TimeoutError, ConnectionError, OSError):
        pass
    finally:
        try:
            writer.close()
        except Exception:
            pass
