#!/usr/bin/env python3
"""Scientific literature discovery and citation verification.

- validate-arxiv: check arXiv identifier format (NNNN.NNNNN or old-style archive/YYMMNNN).
- validate-doi: check DOI format (10.<registrant>/<suffix>).
- parse-bibtex: extract entries (title, author, year, venue) from BibTeX.
- verify: cross-check an arXiv ID against the arXiv API when network is
  available; offline, returns 'unverified-offline' rather than guessing.
Never assert a citation is real unless the check actually ran.
"""

import argparse
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET

ARXIV_NEW = re.compile(r"^\d{4}\.\d{4,5}(v\d+)?$")
ARXIV_OLD = re.compile(r"^[a-z\-]+(\.[A-Z]{2})?/\d{7}(v\d+)?$", re.IGNORECASE)
DOI_RE = re.compile(r"^10\.\d{4,9}/[^\s\"<>]+$")


def valid_arxiv(identifier):
    return bool(ARXIV_NEW.match(identifier) or ARXIV_OLD.match(identifier))


def valid_doi(doi):
    return bool(DOI_RE.match(doi.strip()))


def parse_bibtex(text):
    entries = []
    for m in re.finditer(r"@(\w+)\s*\{\s*([^,]+),([^@]*)\}", text, re.DOTALL):
        kind, key, body = m.group(1).lower(), m.group(2).strip(), m.group(3)
        fields = {}
        for fm in re.finditer(r"(\w+)\s*=\s*[\"{]([^\"}]*)[\"}]", body):
            fields[fm.group(1).lower()] = fm.group(2).strip()
        entries.append({"type": kind, "key": key, "fields": fields})
    return entries


def _strip_ns(tag):
    return tag.split("}")[-1]


def arxiv_lookup(identifier, timeout=10):
    """Query the arXiv API. Returns metadata dict, or raises on network error."""
    url = f"http://export.arxiv.org/api/query?id_list={identifier}"
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        data = resp.read().decode("utf-8", "replace")
    root = ET.fromstring(data)
    entries = [e for e in root.iter() if _strip_ns(e.tag) == "entry"]
    if not entries:
        return None
    e = entries[0]
    get = lambda el, name: next((c.text for c in el if _strip_ns(c.tag) == name), None)
    authors = [a.findtext("{http://www.w3.org/2005/Atom}name") or
               next((c.text for c in a if _strip_ns(c.tag) == "name"), "")
               for a in e if _strip_ns(a.tag) == "author"]
    return {
        "id": identifier,
        "title": (get(e, "title") or "").strip().replace("\n", " "),
        "authors": authors,
        "published": get(e, "published"),
        "summary": (get(e, "summary") or "").strip()[:300],
    }


def main():
    parser = argparse.ArgumentParser(description="Literature discovery and citation verification.")
    sub = parser.add_subparsers(dest="op", required=True)

    p = sub.add_parser("validate-arxiv")
    p.add_argument("--id", required=True)
    p = sub.add_parser("validate-doi")
    p.add_argument("--doi", required=True)
    p = sub.add_parser("parse-bibtex")
    p.add_argument("--file", required=True)
    p = sub.add_parser("verify")
    p.add_argument("--arxiv", help="arXiv ID to cross-check via the arXiv API")
    p.add_argument("--timeout", type=float, default=10)
    p = sub.add_parser("search")
    p.add_argument("--query", required=True, help="arXiv search query")
    p.add_argument("--max", type=int, default=5)
    p.add_argument("--timeout", type=float, default=10)

    args = parser.parse_args()
    out = {"op": args.op}
    try:
        if args.op == "validate-arxiv":
            out["id"] = args.id
            out["valid_format"] = valid_arxiv(args.id)
        elif args.op == "validate-doi":
            out["doi"] = args.doi
            out["valid_format"] = valid_doi(args.doi)
        elif args.op == "parse-bibtex":
            with open(args.file, encoding="utf-8") as fh:
                out["entries"] = parse_bibtex(fh.read())
        elif args.op == "verify":
            if not valid_arxiv(args.arxiv):
                out.update({"id": args.arxiv, "status": "invalid-format"})
            else:
                try:
                    meta = arxiv_lookup(args.arxiv, args.timeout)
                    out.update({"id": args.arxiv, "status": "verified" if meta else "not-found", "metadata": meta})
                except Exception as exc:
                    out.update({"id": args.arxiv, "status": "unverified-offline",
                                "reason": f"network/lookup failed: {exc}"})
        elif args.op == "search":
            import urllib.parse
            q = urllib.parse.quote(args.query)
            url = f"http://export.arxiv.org/api/query?search_query=all:{q}&max_results={args.max}"
            try:
                with urllib.request.urlopen(url, timeout=args.timeout) as resp:
                    root = ET.fromstring(resp.read().decode("utf-8", "replace"))
                results = []
                for e in root.iter():
                    if _strip_ns(e.tag) != "entry":
                        continue
                    get = lambda name: next((c.text for c in e if _strip_ns(c.tag) == name), "")
                    results.append({"title": " ".join(get("title").split()),
                                    "id": get("id"), "published": get("published")})
                out.update({"status": "ok", "results": results})
            except Exception as exc:
                out.update({"status": "unavailable-offline", "reason": f"network/lookup failed: {exc}"})
        print(json.dumps(out, indent=2, default=str))
        return 0
    except Exception as exc:
        print(json.dumps({**out, "error": str(exc)}, default=str), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
