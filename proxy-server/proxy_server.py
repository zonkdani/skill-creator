#!/usr/bin/env python3
"""Entry point: python3 proxy_server.py [--config config.json] [--host H] [--port P]"""

from __future__ import annotations

import argparse
import asyncio
import logging
import signal
import sys

from proxyserver.config import load_config
from proxyserver.server import ProxyServer


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Zero-cost async HTTP/SOCKS5 proxy server.")
    parser.add_argument("--config", default=None, help="path to JSON config file")
    parser.add_argument("--host", default=None, help="listen host (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help="listen port (default 8080)")
    parser.add_argument("--log-level", default=None, help="DEBUG, INFO, WARNING, ...")
    args = parser.parse_args(argv)

    cfg = load_config(args.config)
    if args.host:
        cfg.listen_host = args.host
    if args.port:
        cfg.listen_port = args.port
    if args.log_level:
        cfg.log_level = args.log_level

    logging.basicConfig(
        level=getattr(logging, cfg.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    server = ProxyServer(cfg)

    async def _run():
        await server.start()
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, stop.set)
            except NotImplementedError:
                pass
        await stop.wait()
        await server.close()

    try:
        asyncio.run(_run())
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
