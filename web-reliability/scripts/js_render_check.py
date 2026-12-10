#!/usr/bin/env python3
"""Detect whether a page depends on JavaScript rendering.

Fetches the raw HTML once and applies heuristics (text-to-markup ratio,
script density, empty root containers, SPA markers). With --render, if
Playwright or Selenium is already installed, renders the page headlessly and
compares extracted text. Read-only. Standard library only for the default
path; rendering is optional and uses only pre-installed packages.
"""

import argparse
import importlib.util
import json
import re
import sys
import urllib.request


def fetch_html(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": "web-reliability/1.0 (js check)"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read().decode("utf-8", "replace")


def heuristics(html):
    scripts = len(re.findall(r"<script\b", html, re.I))
    text = re.sub(r"<[^>]+>", " ", html)
    text_len = len(re.sub(r"\s+", " ", text).strip())
    html_len = len(html)
    ratio = round(text_len / max(html_len, 1), 3)
    empty_root = bool(re.search(r'<div[^>]*id=["\']?(root|app|__next)["\']?[^>]*>\s*</div>', html, re.I))
    spa_markers = [m for m in ("__NEXT_DATA__", "__INITIAL_STATE__", "window.__", "ng-app", "data-reactroot")
                   if m in html]
    likely_js = ratio < 0.05 or empty_root or len(spa_markers) > 0 or scripts > 20
    return {
        "html_length": html_len,
        "text_length": text_len,
        "text_to_markup_ratio": ratio,
        "script_tags": scripts,
        "empty_root_container": empty_root,
        "spa_markers": spa_markers,
        "likely_requires_js": likely_js,
    }


def render_with_playwright(url):
    if importlib.util.find_spec("playwright") is None:
        return None
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page()
        page.goto(url, timeout=20000)
        text = page.inner_text("body")
        browser.close()
    return len(text.strip())


def main():
    p = argparse.ArgumentParser(description="Detect JavaScript-dependent pages")
    p.add_argument("url")
    p.add_argument("--render", action="store_true", help="also render headlessly if a browser lib is installed")
    args = p.parse_args()
    url = args.url if args.url.startswith(("http://", "https://")) else "https://" + args.url

    try:
        status, html = fetch_html(url)
    except Exception as exc:
        print(json.dumps({"url": url, "error": str(exc)}, indent=2))
        return 1

    out = {"url": url, "status": status}
    out.update(heuristics(html))
    if args.render:
        rendered_len = render_with_playwright(url)
        out["rendered_text_length"] = rendered_len
        out["render_available"] = rendered_len is not None
        if rendered_len is not None:
            out["js_adds_content"] = rendered_len > out["text_length"] * 2
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
