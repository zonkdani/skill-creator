# Website-side blocking vs platform-level restrictions

When a request fails, first classify *who* is refusing and *why*. The remedy
and the ethics differ, and this skill never helps bypass either.

## Website-side blocking (the destination site's own decision)

Signs:
- 403/429 from the origin server or its CDN/WAF (see `Server`, `CF-Ray`,
  `Via` headers).
- IP reputation services report abuse history for your IP or ASN.
- The block changes when testing from a different, authorized vantage point
  (`scripts/vps_check.py`), i.e. it is specific to your IP/network.
- Geo-blocking: the site refuses based on your IP's country.

Meaning: the website operator (or their security provider) has decided to
refuse or throttle you. Respect it. Next steps: check your IP reputation,
stop the behavior that triggered the block, wait out rate limits, or contact
the site's support/abuse channel.

## Platform-level restrictions (the host platform's own rules)

Signs:
- Access is restricted regardless of network, IP, or vantage point.
- The restriction concerns content or usage policy (sometimes called
  Sentinel-style platform restrictions) rather than connectivity.
- Error pages or messages reference the platform's policy, not the website.

Meaning: the platform hosting the agent or the content applies its own
policy layer. This is not a network fault and must not be worked around with
proxies, alternate vantage points, or evasion tricks.

## Decision table

| Observation | Classification | Compliant response |
| ----------- | -------------- | ------------------ |
| 403 only from your IP, clean from another vantage point | Website-side IP block | Respect the ban; check reputation; contact site owner |
| 403/429 from every vantage point | Website-side general block or outage | Wait, check status pages, contact site owner |
| 429 with Retry-After | Rate limit | Wait the indicated time; slow down (`scripts/rate_limit.py`) |
| Restriction identical everywhere, policy-flavored message | Platform-level restriction | Comply with the platform policy; do not attempt to bypass |
| DNS SERVFAIL/NXDOMAIN everywhere | DNS misconfiguration | Fix authoritative records; do not spoof DNS |

## Hard rule

Distinguishing these categories is for diagnosis and compliance. Under no
circumstances use the vantage-point check, alternate resolvers, or any other
technique in this skill to evade a website ban, a security control, or a
platform restriction.
