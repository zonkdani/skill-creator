#!/usr/bin/env python3
"""DNS diagnostics for a domain.

Resolves A/AAAA locally, then queries A, AAAA, MX, NS, and TXT records from
two public DNS-over-HTTPS resolvers (Cloudflare and Google) so local resolver
answers can be compared with public ones. Standard library only.
"""

import json
import socket
import sys
import urllib.parse
import urllib.request

RECORD_TYPES = ["A", "AAAA", "MX", "NS", "TXT"]
DOH = {
    "cloudflare": "https://cloudflare-dns.com/dns-query",
    "google": "https://dns.google/resolve",
}


def doh_query(resolver, name, rtype, timeout=8):
    url = f"{resolver}?{urllib.parse.urlencode({'name': name, 'type': rtype})}"
    req = urllib.request.Request(url, headers={"Accept": "application/dns-json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8", "replace"))
    answers = [
        {"type": a.get("type"), "data": a.get("data")}
        for a in data.get("Answer", [])
    ]
    return {"status": data.get("Status"), "answers": answers}


def local_resolve(name):
    out = {}
    try:
        infos = socket.getaddrinfo(name, None)
        out["addresses"] = sorted({info[4][0] for info in infos})
    except socket.gaierror as exc:
        out["error"] = str(exc)
    return out


def main():
    if len(sys.argv) != 2:
        print("usage: dns_diag.py <domain>", file=sys.stderr)
        return 2
    domain = sys.argv[1].strip().rstrip(".")
    out = {"domain": domain, "local": local_resolve(domain), "doh": {}}
    for rname, resolver in DOH.items():
        out["doh"][rname] = {}
        for rtype in RECORD_TYPES:
            try:
                out["doh"][rname][rtype] = doh_query(resolver, domain, rtype)
            except Exception as exc:
                out["doh"][rname][rtype] = {"error": str(exc)}
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
