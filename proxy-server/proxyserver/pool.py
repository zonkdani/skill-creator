"""Idle connection pool for plain-HTTP forwards (not used for CONNECT tunnels)."""

from __future__ import annotations

import asyncio
import time
from typing import Dict, Optional, Tuple

PoolKey = Tuple[str, str, int]


class ConnectionPool:
    def __init__(self, max_size: int = 32, idle_timeout: float = 30.0):
        self.max_size = max_size
        self.idle_timeout = idle_timeout
        self._idle: Dict[PoolKey, list] = {}
        self._size = 0

    def get(self, key: PoolKey) -> Optional[Tuple[object, object]]:
        entries = self._idle.get(key)
        if not entries:
            return None
        while entries:
            writer, last_used = entries.pop()
            self._size -= 1
            if time.monotonic() - last_used > self.idle_timeout or writer.is_closing():
                try:
                    writer.close()
                except Exception:
                    pass
                continue
            return getattr(writer, "_pool_reader", None), writer
        return None

    def put(self, key: PoolKey, reader, writer) -> bool:
        """Store a connection for reuse. Returns False if it was closed instead."""
        if writer.is_closing() or self._size >= self.max_size:
            try:
                writer.close()
            except Exception:
                pass
            return False
        self._idle.setdefault(key, []).append((writer, time.monotonic()))
        # stash the reader on the writer so get() can return both
        writer._pool_reader = reader
        self._size += 1
        return True

    def close_all(self) -> None:
        for entries in self._idle.values():
            for writer, _ in entries:
                try:
                    writer.close()
                except Exception:
                    pass
        self._idle.clear()
        self._size = 0

    @property
    def size(self) -> int:
        return self._size
