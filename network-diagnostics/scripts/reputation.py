#!/usr/bin/env python3
"""Look up ASN, network owner, country, and abuse reputation for an IP.

Uses free public endpoints (ip-api.com, ipinfo.io). If the environment
variable ABUSEIPDB_API_KEY is set, also queries AbuseIPDB. The key is read
from the environment only and is never printed. Standard library only.
"""

import json
import os
import sys
import urllib.parse
import urllib.request


def get_json(url, headers=None, timeout=10):
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def main():
    if len(sys.argv) != 2:
        print("usage: reputation.py <ip>", file=sys.stderr)
        return 2
    ip = sys.argv[1].strip()
    out = {"ip": ip}

    try:
        q = urllib.parse.urlencode({
            "fields": "status,country,countryCode,regionName,city,isp,org,as,proxy,hosting"
        })
        data = get_json(f"https://ip-api.com/json/{urllib.parse.quote(ip)}?{q}")
        out["ip-api"] = data
    except Exception as exc:
        out["ip-api"] = f"error: {exc}"

    try:
        data = get_json(f"https://ipinfo.io/{urllib.parse.quote(ip)}/json")
        out["ipinfo"] = {k: data.get(k) for k in ("asn", "org", "country", "city", "hostname")}
    except Exception as exc:
        out["ipinfo"] = f"error: {exc}"

    api_key = os.environ.get("ABUSEIPDB_API_KEY")
    if api_key:
        try:
            url = "https://api.abuseipdb.com/api/v2/check?" + urllib.parse.urlencode(
                {"ipAddress": ip, "maxAgeInDays": 90})
            data = get_json(url, headers={"Key": api_key, "Accept": "application/json"})
            d = data.get("data", {})
            out["abuseipdb"] = {
                "abuseConfidenceScore": d.get("abuseConfidenceScore"),
                "totalReports": d.get("totalReports"),
                "lastReportedAt": d.get("lastReportedAt"),
                "isp": d.get("isp"),
                "usageType": d.get("usageType"),
            }
        except Exception as exc:
            out["abuseipdb"] = f"error: {exc}"
    else:
        out["abuseipdb"] = "skipped: set ABUSEIPDB_API_KEY in the environment to enable"

    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
