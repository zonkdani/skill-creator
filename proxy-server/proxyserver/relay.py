"""Bidirectional byte relay with idle timeout."""

from __future__ import annotations

import asyncio


async def _pump(src, dst, idle_timeout: float) -> None:
    try:
        while True:
            data = await asyncio.wait_for(src.read(65536), timeout=idle_timeout)
            if not data:
                break
            dst.write(data)
            await dst.drain()
    except (asyncio.TimeoutError, ConnectionError, OSError, asyncio.IncompleteReadError):
        pass


async def relay(client_reader, client_writer, remote_reader, remote_writer,
                idle_timeout: float, grace: float = 2.0) -> None:
    """Pump bytes both ways until either side closes or goes idle, then shut down."""
    t1 = asyncio.create_task(_pump(client_reader, remote_writer, idle_timeout))
    t2 = asyncio.create_task(_pump(remote_reader, client_writer, idle_timeout))
    _done, pending = await asyncio.wait({t1, t2}, return_when=asyncio.FIRST_COMPLETED)
    if pending:
        await asyncio.wait(pending, timeout=grace)
    for task in pending:
        task.cancel()
    await asyncio.gather(t1, t2, return_exceptions=True)
    for writer in (client_writer, remote_writer):
        try:
            writer.close()
        except Exception:
            pass
