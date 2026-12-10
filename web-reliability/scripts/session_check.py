#!/usr/bin/env python3
"""Inspect session/cookie health for a URL without exposing values.

Performs one request and reports Set-Cookie cookie NAMES and their
attributes (Secure, HttpOnly, SameSite, Expires, Max-Age, Domain, Path).
Cookie values are never read, printed, or stored. Also flags redirects to
login pages as a session-expiry signal. Standard library only.
"""

import argparse
import json
import sys
import urllib.error
import urllib.request


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def parse_cookie_attrs(set_cookie):
    parts = [p.strip() for p in set_cookie.split(";")]
    name = parts[0].split("=", 1)[0] if parts else ""
    attrs = {}
    for p in parts[1:]:
        if "=" in p:
            k, v = p.split("=", 1)
            attrs[k.strip().lower()] = v.strip()
        else:
            attrs[p.lower()] = True
    return name, attrs


def main():
    p = argparse.ArgumentParser(description="Session/cookie health check (values never exposed)")
    p.add_argument("url")
    args = p.parse_args()
    url = args.url if args.url.startswith(("http://", "https://")) else "https://" + args.url

    opener = urllib.request.build_opener(NoRedirect)
    req = urllib.request.Request(url, headers={"User-Agent": "web-reliability/1.0 (session check)"})
    out = {"url": url}
    try:
        with opener.open(req, timeout=15) as resp:
            out["status"] = resp.status
            headers = resp.headers
    except urllib.error.HTTPError as exc:
        out["status"] = exc.code
        headers = exc.headers
    except Exception as exc:
        out["status"] = None
        out["error"] = str(exc)
        print(json.dumps(out, indent=2))
        return 1

    cookies = []
    for sc in headers.get_all("Set-Cookie") or []:
        name, attrs = parse_cookie_attrs(sc)
        cookies.append({"name": name, "attributes": attrs})
    out["cookies"] = cookies
    out["cookie_value_exposed"] = False

    location = headers.get("Location", "")
    out["redirect_location"] = location or None
    if out["status"] in (301, 302, 303, 307, 308) and location:
        lowered = location.lower()
        out["possible_session_expiry"] = any(
            w in lowered for w in ("login", "signin", "sign-in", "auth", "session"))
    elif out["status"] == 401:
        out["possible_session_expiry"] = True
    else:
        out["possible_session_expiry"] = False

    session_cookie = [c for c in cookies if "session" in c["name"].lower() or "token" in c["name"].lower()]
    out["session_cookies_present"] = bool(session_cookie)
    out["session_cookie_attributes_ok"] = all(
        c["attributes"].get("httponly") and c["attributes"].get("secure")
        for c in session_cookie) if session_cookie else None
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
