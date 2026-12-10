#!/usr/bin/env python3
"""Authorized, read-only connectivity check from an external host you control.

Runs exactly one HTTP status probe of --url on --host over ssh (BatchMode,
no interactive session) and reports the result. Requires the --i-authorize
flag as an explicit acknowledgement that you own or are authorized to use the
host. Purpose is diagnosis only: determining whether a block is specific to
your IP or general. It must never be used to route around a ban or bypass a
block. Standard library only.
"""

import argparse
import json
import shlex
import subprocess
import sys


def main():
    p = argparse.ArgumentParser(description="Authorized external vantage-point check")
    p.add_argument("--host", required=True, help="ssh destination (user@host) you are authorized to use")
    p.add_argument("--url", required=True, help="target URL to probe once")
    p.add_argument("--i-authorize", action="store_true",
                   help="confirm you own or are explicitly authorized to use --host")
    args = p.parse_args()

    if not args.i_authorize:
        print("refusing: pass --i-authorize to confirm you are authorized to use this host",
              file=sys.stderr)
        return 2
    if not args.url.startswith(("http://", "https://")):
        print("refusing: --url must start with http:// or https://", file=sys.stderr)
        return 2

    remote_cmd = (
        "curl -sS -o /dev/null -w '%{http_code}' --max-time 15 "
        + shlex.quote(args.url)
    )
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
           args.host, remote_cmd]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=40)
        out = {
            "vantage_host": args.host,
            "target_url": args.url,
            "http_status_from_vantage": proc.stdout.strip() or None,
            "ssh_exit_code": proc.returncode,
            "ssh_stderr": proc.stderr.strip()[:300] or None,
            "note": "Single read-only probe for diagnosis; never use to circumvent a block.",
        }
        print(json.dumps(out, indent=2))
        return 0 if proc.returncode == 0 else 1
    except Exception as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
