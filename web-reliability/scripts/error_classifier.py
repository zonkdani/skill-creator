#!/usr/bin/env python3
"""Classify a browser/network error or HTTP status and suggest recovery.

Maps common browser error strings and HTTP status codes to a category, a
plain-language explanation, and a bounded recovery step. Read-only; makes no
network requests. Standard library only.
"""

import argparse
import json

ERROR_MAP = {
    "ERR_NAME_NOT_RESOLVED": ("dns", "Domain name did not resolve.",
                              "Check spelling; run DNS diagnostics (optional network-diagnostics skill)."),
    "ERR_CONNECTION_REFUSED": ("connection", "The host actively refused the connection.",
                               "Service may be down or port closed; verify the URL and retry later."),
    "ERR_CONNECTION_TIMED_OUT": ("timeout", "Connection attempt timed out.",
                                 "Check local connectivity/firewall; test stability; retry with backoff."),
    "ERR_CONNECTION_RESET": ("connection", "Connection was reset by the peer.",
                             "Transient network issue or server-side drop; retry with backoff, then check stability."),
    "ERR_TLS": ("tls", "TLS handshake failed.",
                "Check system clock, certificates, or TLS version mismatch; try once more later."),
    "ERR_SSL_PROTOCOL_ERROR": ("tls", "SSL/TLS protocol error.",
                               "Server may require a different TLS version; do not weaken local TLS settings."),
    "ERR_TOO_MANY_REDIRECTS": ("redirect-loop", "Too many redirects.",
                               "Inspect the redirect chain (Location headers); likely a misconfiguration."),
    "ERR_EMPTY_RESPONSE": ("server", "Server returned an empty response.",
                           "Origin may be overloaded or crashing; retry with backoff."),
    "ERR_INTERNET_DISCONNECTED": ("offline", "No internet connection.",
                                  "Check local network; run connection stability probes once restored."),
}

STATUS_MAP = {
    401: ("auth", "Authentication required or session expired.",
          "Re-authenticate through the normal login flow; check session health."),
    403: ("blocked", "Forbidden — possible IP/geo/WAF block.",
          "Respect the block; check IP reputation via network-diagnostics if installed; contact site owner."),
    404: ("not-found", "Resource not found.", "Verify the URL."),
    429: ("rate-limited", "Too many requests.",
          "Honor Retry-After / X-RateLimit-*; wait, then slow down. Never evade."),
    500: ("server", "Internal server error.", "Retry with capped backoff; check if outage is general."),
    502: ("server", "Bad gateway — upstream failure.", "Retry with backoff; likely transient."),
    503: ("server", "Service unavailable.", "Honor Retry-After if present; retry later."),
    504: ("server", "Gateway timeout.", "Retry with backoff; check connection stability."),
}


def main():
    p = argparse.ArgumentParser(description="Classify an error and suggest recovery")
    p.add_argument("--error", help="browser error string, e.g. ERR_CONNECTION_TIMED_OUT")
    p.add_argument("--status", type=int, help="HTTP status code")
    args = p.parse_args()
    if not args.error and args.status is None:
        p.error("provide --error or --status")

    if args.error:
        key = args.error.strip().upper()
        hit = ERROR_MAP.get(key)
        if not hit and key in ERROR_MAP:
            hit = ERROR_MAP[key]
        if hit is None:
            for k, v in ERROR_MAP.items():
                if k in key:
                    hit = v
                    key = k
                    break
        if hit is None:
            out = {"input": args.error, "category": "unknown",
                   "explanation": "Unrecognized error string.",
                   "recovery": "Search the exact message; run connection stability and session checks."}
        else:
            category, explanation, recovery = hit
            out = {"input": args.error, "matched": key, "category": category,
                   "explanation": explanation, "recovery": recovery}
    else:
        hit = STATUS_MAP.get(args.status)
        if hit is None:
            category = "success" if args.status < 400 else ("redirect" if args.status < 400 else "other")
            out = {"input": args.status, "category": category,
                   "explanation": "No specific guidance for this status.",
                   "recovery": "Consult references/browser-errors.md."}
        else:
            category, explanation, recovery = hit
            out = {"input": args.status, "category": category,
                   "explanation": explanation, "recovery": recovery}

    out["retry_policy"] = "max 3 retries, exponential backoff, stop on 429"
    out["delegate"] = ("network-diagnostics skill (optional) for IP/DNS/reputation"
                       if out["category"] in ("dns", "connection", "timeout", "blocked", "rate-limited")
                       else None)
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
