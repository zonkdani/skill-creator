# Policy for the authorized external vantage-point check

`scripts/vps_check.py` exists to answer one diagnostic question: *is this
block specific to my IP/network, or is it general?*

## Requirements

1. You must own the remote host, or have explicit authorization from its
   owner, and pass `--i-authorize` on every invocation.
2. The check performs exactly one read-only HTTP status probe of the target
   URL from that host (`curl -o /dev/null -w '%{http_code}'`), via ssh in
   BatchMode. No data is uploaded, nothing on the remote host is modified.
3. The target URL must be a normal `http://` or `https://` URL.

## Permitted use

- Confirming whether a 403/429 is IP-specific or general.
- Confirming whether an outage is general or local to your network.

## Prohibited use

- Routing around an IP ban, geo-block, or WAF rule.
- Using the vantage point to keep accessing content after being blocked.
- Any repeated hammering, scraping, or load against the target.
- Any use against a host you are not authorized to use.

If the check shows the block is specific to your IP, the compliant next step
is to stop the triggering behavior, check your IP reputation, and contact the
site owner — not to keep probing from other vantage points.
