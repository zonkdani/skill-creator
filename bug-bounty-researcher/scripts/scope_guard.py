#!/usr/bin/env python3
"""Scope and authorization guard for authorized bug bounty testing.

Loads a JSON scope file and decides whether a target may be touched at all
(passive) or actively tested. Active testing additionally requires the scope
file to set "active_testing_authorized": true AND the operator to pass
--confirm-authorization, modeling explicit written authorization.

Exit codes: 0 = allowed, 1 = denied, 2 = usage/config error.
"""

import argparse
import datetime
import ipaddress
import json
import os
import sys
from urllib.parse import urlparse

PRIVATE_NETWORKS = [
    ipaddress.ip_network(n)
    for n in (
        "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
        "127.0.0.0/8", "169.254.0.0/16", "0.0.0.0/8", "::1/128",
        "fc00::/7", "fe80::/10",
    )
]


def load_scope(path):
    with open(path, encoding="utf-8") as fh:
        scope = json.load(fh)
    if not isinstance(scope, dict):
        raise ValueError("scope file must be a JSON object")
    return scope


def today():
    return datetime.date.today()


def authorization_state(scope, now=None):
    """Return (ok, reason) for the base (passive) authorization."""
    now = now or today()
    if scope.get("authorized") is not True:
        return False, "scope file does not record an explicit authorization (authorized: true)"
    ref = scope.get("authorization_ref")
    if not isinstance(ref, str) or not ref.strip():
        return False, "missing authorization_ref (program policy or written permission reference)"
    expires = scope.get("expires")
    if not expires:
        return False, "missing expiration date for the authorization"
    try:
        exp = datetime.date.fromisoformat(str(expires)[:10])
    except ValueError:
        return False, f"unparseable expiration date: {expires!r}"
    if exp < now:
        return False, f"authorization expired on {exp.isoformat()}"
    return True, "authorized"


def active_state(scope, confirm_flag):
    ok, reason = authorization_state(scope)
    if not ok:
        return False, reason
    if scope.get("active_testing_authorized") is not True:
        return False, "scope file does not authorize active testing (active_testing_authorized: true)"
    if not confirm_flag:
        return False, "active testing requires the explicit --confirm-authorization flag"
    return True, "active testing authorized"


def extract_host(target):
    """Accept a bare host, host:port, or URL; return (host, port or None)."""
    target = target.strip()
    if "://" not in target:
        target = "http://" + target
    parsed = urlparse(target)
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        raise ValueError(f"could not extract host from {target!r}")
    return host, parsed.port


def is_private(host):
    try:
        addr = ipaddress.ip_address(host)
        return any(addr in net for net in PRIVATE_NETWORKS)
    except ValueError:
        return False


def entry_matches(host, entry):
    etype = entry.get("type", "domain")
    value = str(entry.get("value", "")).lower().rstrip(".")
    if not value:
        return False
    if etype == "domain":
        return host == value or host.endswith("." + value)
    if etype == "wildcard":
        return host.endswith("." + value) and host != value
    if etype == "ip":
        return host == value
    if etype == "cidr":
        try:
            addr = ipaddress.ip_address(host)
            return addr in ipaddress.ip_network(value, strict=False)
        except ValueError:
            return False
    return False


def target_allowed(scope, target):
    """Return (allowed, reason) for touching the target at all."""
    try:
        host, _port = extract_host(target)
    except ValueError as exc:
        return False, str(exc)
    out_entries = scope.get("out_of_scope", []) or []
    for entry in out_entries:
        if entry_matches(host, entry):
            return False, f"{host} is explicitly out of scope"
    in_entries = scope.get("in_scope", []) or []
    matched = None
    for entry in in_entries:
        if entry_matches(host, entry):
            matched = entry
            break
    if matched is None:
        return False, f"{host} is not listed in scope; refusing to touch it"
    if is_private(host) and matched.get("allow_private") is not True:
        return False, f"{host} is a private/internal address and the scope entry does not allow_private"
    return True, f"{host} is in scope"


def decide(scope, target, active=False, confirm=False):
    if active:
        ok, reason = active_state(scope, confirm)
        if not ok:
            return False, "active testing denied: " + reason
    else:
        ok, reason = authorization_state(scope)
        if not ok:
            return False, "not authorized: " + reason
    return target_allowed(scope, target)


def main():
    parser = argparse.ArgumentParser(description="Enforce bug bounty scope and authorization.")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("check", "check-active"):
        p = sub.add_parser(name, help="passive check" if name == "check" else "active testing check")
        p.add_argument("--scope", required=True, help="Path to the JSON scope file")
        p.add_argument("--target", required=True, help="Host, host:port, or URL to test")
        if name == "check-active":
            p.add_argument("--confirm-authorization", action="store_true",
                           help="Explicit confirmation that active testing is authorized")
    args = parser.parse_args()

    try:
        scope = load_scope(args.scope)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"DENIED: cannot load scope file: {exc}", file=sys.stderr)
        return 2

    active = args.command == "check-active"
    confirm = getattr(args, "confirm_authorization", False)
    allowed, reason = decide(scope, args.target, active=active, confirm=confirm)
    if allowed:
        print(f"ALLOWED: {reason}")
        return 0
    print(f"DENIED: {reason}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
