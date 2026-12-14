"""Configuration loading for the proxy server.

Configuration comes from a JSON file (path via --config or the PROXY_CONFIG
environment variable) with optional environment overrides. No secrets are
required in the file itself: user entries map a username to a password hash
produced by ``python3 -m proxyserver.genpass``.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class UpstreamConfig:
    """Optional authenticated upstream proxy."""

    scheme: str  # "http" (CONNECT) or "socks5"
    host: str
    port: int
    username: Optional[str] = None
    password: Optional[str] = None

    def __post_init__(self) -> None:
        if self.scheme not in ("http", "socks5"):
            raise ValueError(f"unsupported upstream scheme: {self.scheme!r}")


@dataclass
class Config:
    listen_host: str = "127.0.0.1"
    listen_port: int = 8080
    require_auth: bool = True
    users: dict = field(default_factory=dict)
    upstream: Optional[UpstreamConfig] = None
    connect_timeout: float = 10.0
    handshake_timeout: float = 15.0
    idle_timeout: float = 300.0
    max_header_bytes: int = 65536
    max_connections_per_client: int = 64
    rate_limit_per_minute: float = 120.0
    rate_burst: float = 20.0
    allowed_ports: Optional[list] = None  # None means all ports
    denied_ports: list = field(default_factory=list)
    allowed_domains: list = field(default_factory=list)  # suffix match; empty = all
    denied_domains: list = field(default_factory=list)
    block_private_destinations: bool = True
    health_host: str = "127.0.0.1"
    health_port: int = 0  # 0 disables the health endpoint
    probe_target: str = "example.com:80"  # used by /readyz when upstream is set
    pool_max_size: int = 32
    pool_idle_timeout: float = 30.0
    log_level: str = "INFO"


def _env_bool(name: str, default: bool) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


def load_config(path: Optional[str] = None) -> Config:
    """Load configuration from a JSON file plus environment overrides."""
    path = path or os.environ.get("PROXY_CONFIG")
    data = {}
    if path:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)

    cfg = Config(
        listen_host=data.get("listen_host", "127.0.0.1"),
        listen_port=int(data.get("listen_port", 8080)),
        require_auth=bool(data.get("require_auth", True)),
        users=dict(data.get("users", {})),
        connect_timeout=float(data.get("connect_timeout", 10.0)),
        handshake_timeout=float(data.get("handshake_timeout", 15.0)),
        idle_timeout=float(data.get("idle_timeout", 300.0)),
        max_header_bytes=int(data.get("max_header_bytes", 65536)),
        max_connections_per_client=int(data.get("max_connections_per_client", 64)),
        rate_limit_per_minute=float(data.get("rate_limit_per_minute", 120.0)),
        rate_burst=float(data.get("rate_burst", 20.0)),
        allowed_ports=data.get("allowed_ports"),
        denied_ports=list(data.get("denied_ports", [])),
        allowed_domains=list(data.get("allowed_domains", [])),
        denied_domains=list(data.get("denied_domains", [])),
        block_private_destinations=bool(data.get("block_private_destinations", True)),
        health_host=data.get("health_host", "127.0.0.1"),
        health_port=int(data.get("health_port", 0)),
        probe_target=str(data.get("probe_target", "example.com:80")),
        pool_max_size=int(data.get("pool_max_size", 32)),
        pool_idle_timeout=float(data.get("pool_idle_timeout", 30.0)),
        log_level=str(data.get("log_level", "INFO")),
    )
    up = data.get("upstream")
    if up:
        cfg.upstream = UpstreamConfig(
            scheme=up["scheme"],
            host=up["host"],
            port=int(up["port"]),
            username=up.get("username"),
            password=up.get("password"),
        )

    # Environment overrides (useful for secret injection in hosted environments).
    if os.environ.get("PROXY_LISTEN_HOST"):
        cfg.listen_host = os.environ["PROXY_LISTEN_HOST"]
    if os.environ.get("PROXY_LISTEN_PORT"):
        cfg.listen_port = int(os.environ["PROXY_LISTEN_PORT"])
    if os.environ.get("PROXY_REQUIRE_AUTH"):
        cfg.require_auth = _env_bool("PROXY_REQUIRE_AUTH", cfg.require_auth)
    users_json = os.environ.get("PROXY_USERS_JSON")
    if users_json:
        cfg.users.update(json.loads(users_json))
    if os.environ.get("PROXY_UPSTREAM"):
        # Format: scheme://[user:pass@]host:port
        cfg.upstream = _parse_upstream_env(os.environ["PROXY_UPSTREAM"])
    return cfg


def _parse_upstream_env(spec: str) -> UpstreamConfig:
    from urllib.parse import urlsplit

    parts = urlsplit(spec if "://" in spec else f"http://{spec}")
    username = parts.username
    password = parts.password
    if username and password is None:
        # allow user@host without password
        password = ""
    return UpstreamConfig(
        scheme=parts.scheme or "http",
        host=parts.hostname or "",
        port=parts.port or (443 if parts.scheme == "https" else 1080 if parts.scheme == "socks5" else 8080),
        username=username,
        password=password,
    )
