"""Authentication: PBKDF2-hashed passwords and constant-time comparison."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
from typing import Optional, Tuple

ITERATIONS = 200_000


def hash_password(password: str, iterations: int = ITERATIONS) -> str:
    """Return a storable password hash: pbkdf2_sha256$iterations$salt_hex$hash_hex."""
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${dk.hex()}"


def verify_password(stored: str, password: str) -> bool:
    """Verify a password against a stored hash in constant time."""
    try:
        algo, iters, salt_hex, hash_hex = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iters)
        )
        return hmac.compare_digest(dk.hex(), hash_hex)
    except (ValueError, TypeError, AttributeError):
        return False


def parse_proxy_authorization(header: Optional[str]) -> Optional[Tuple[str, str]]:
    """Parse a 'Proxy-Authorization: Basic ...' header into (username, password)."""
    if not header:
        return None
    parts = header.split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "basic":
        return None
    try:
        decoded = base64.b64decode(parts[1].strip(), validate=True).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return None
    if ":" not in decoded:
        return None
    user, _, password = decoded.partition(":")
    return user, password


class Authenticator:
    """Checks credentials against the configured user table."""

    def __init__(self, users: dict, require_auth: bool = True):
        self.users = users or {}
        self.require_auth = require_auth

    def check(self, username: Optional[str], password: Optional[str]) -> bool:
        if not self.require_auth:
            return True
        if not username:
            return False
        stored = self.users.get(username)
        if stored is None:
            return False
        return verify_password(stored, password or "")
