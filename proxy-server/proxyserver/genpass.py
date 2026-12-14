"""Generate or verify password hashes for the proxy user table.

Usage:
  python3 -m proxyserver.genpass            # prompt for a password, print hash
  python3 -m proxyserver.genpass --verify HASH   # prompt for password, check it
"""

from __future__ import annotations

import argparse
import getpass

from .auth import hash_password, verify_password


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Password hash tool for proxy users.")
    parser.add_argument("--verify", metavar="HASH", default=None,
                        help="verify a password against an existing hash")
    args = parser.parse_args(argv)
    if args.verify:
        password = getpass.getpass("Password to verify: ")
        print("MATCH" if verify_password(args.verify, password) else "NO MATCH")
        return 0 if verify_password(args.verify, password) else 1
    password = getpass.getpass("New proxy password: ")
    confirm = getpass.getpass("Confirm password: ")
    if password != confirm:
        print("passwords do not match", flush=True)
        return 1
    if not password:
        print("empty password rejected", flush=True)
        return 1
    print(hash_password(password))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
