"""Per-client rate limiting (token bucket) and connection caps."""

from __future__ import annotations

import time


class ClientLimiter:
    def __init__(self, rate_per_minute: float, burst: float, max_connections: int):
        self.rate = max(rate_per_minute, 0.0) / 60.0  # tokens per second
        self.burst = max(burst, 1.0)
        self.max_connections = max_connections
        self._tokens = {}  # ip -> [tokens, last_refill_monotonic]
        self._connections = {}  # ip -> active connection count

    def acquire(self, client_ip: str) -> bool:
        """Try to register a new connection for this client. Returns False if limited."""
        now = time.monotonic()
        entry = self._tokens.get(client_ip)
        if entry is None:
            entry = [self.burst, now]
            self._tokens[client_ip] = entry
        tokens, last = entry
        tokens = min(self.burst, tokens + (now - last) * self.rate)
        entry[0], entry[1] = tokens, now
        if self._connections.get(client_ip, 0) >= self.max_connections:
            return False
        if tokens < 1.0:
            return False
        entry[0] = tokens - 1.0
        self._connections[client_ip] = self._connections.get(client_ip, 0) + 1
        return True

    def release(self, client_ip: str) -> None:
        self._connections[client_ip] = max(0, self._connections.get(client_ip, 0) - 1)
