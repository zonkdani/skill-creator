"""Destination access control: ports, domain suffixes, and address blocking."""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from typing import Optional, Tuple

BLOCKED_NETS = [
    ipaddress.ip_network(n)
    for n in (
        "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8",
        "169.254.0.0/16", "172.16.0.0/12", "192.0.0.0/24", "192.0.2.0/24",
        "192.168.0.0/16", "198.18.0.0/15", "198.51.100.0/24", "203.0.113.0/24",
        "224.0.0.0/4", "240.0.0.0/4",
        "::1/128", "::/128", "fc00::/7", "fe80::/10", "ff00::/8",
    )
]


class AccessControl:
    def __init__(
        self,
        allowed_ports: Optional[list] = None,
        denied_ports=(),
        allowed_domains=(),
        denied_domains=(),
        block_private: bool = True,
    ):
        self.allowed_ports = set(allowed_ports) if allowed_ports is not None else None
        self.denied_ports = set(denied_ports)
        self.allowed_domains = [d.lower().rstrip(".") for d in allowed_domains]
        self.denied_domains = [d.lower().rstrip(".") for d in denied_domains]
        self.block_private = block_private

    @staticmethod
    def _is_blocked(ip: ipaddress.ip_address) -> bool:
        return any(ip in net for net in BLOCKED_NETS)

    async def check(self, host: str, port: int) -> Tuple[bool, str]:
        """Return (allowed, reason). Resolves hostnames to enforce address rules."""
        h = host.lower().rstrip(".")
        if self.allowed_ports is not None and port not in self.allowed_ports:
            return False, f"port {port} not in allowed ports"
        if port in self.denied_ports:
            return False, f"port {port} is denied"
        for d in self.denied_domains:
            if h == d or h.endswith("." + d):
                return False, f"domain {h} matches denied entry {d}"
        if self.allowed_domains and not any(
            h == d or h.endswith("." + d) for d in self.allowed_domains
        ):
            return False, f"domain {h} not in allowlist"
        try:
            ip = ipaddress.ip_address(h)
            if self.block_private and self._is_blocked(ip):
                return False, f"address {h} is blocked (private/reserved)"
            return True, "ok"
        except ValueError:
            pass
        if self.block_private:
            try:
                loop = asyncio.get_event_loop()
                infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            except socket.gaierror:
                return False, f"cannot resolve host {h}"
            for info in infos:
                ip = ipaddress.ip_address(info[4][0])
                if self._is_blocked(ip):
                    return False, f"host {h} resolves to blocked address {ip}"
        return True, "ok"
