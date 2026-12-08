#!/usr/bin/env python3
"""Intentionally vulnerable test application for local skill tests.

Binds to 127.0.0.1 ONLY and is meant to be exercised solely through the
skill's scope guard with a scope entry that sets allow_private: true.
Endpoints simulate common vulnerability classes with benign behavior:
reflected input, simulated SQL error, and an open redirect. No real database,
no file access, no destructive behavior.
"""

import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse


class VulnerableHandler(BaseHTTPRequestHandler):
    server_version = "VulnerableFixture/1.0"

    def _send(self, code, body, extra_headers=None):
        payload = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)

    def _params(self):
        parsed = urlparse(self.path)
        return parsed.path, {k: v[0] for k, v in parse_qs(parsed.query).items()}

    def do_GET(self):
        path, params = self._params()
        if path == "/":
            self._send(200, "<html><body><h1>Vulnerable fixture</h1>"
                            "<a href='/search?q=test'>search</a> "
                            "<a href='/item?id=1'>item</a> "
                            "<a href='/redirect?url=/'>redirect</a></body></html>")
        elif path == "/search":
            q = params.get("q", "")
            self._send(200, f"<html><body><h1>Results for {q}</h1></body></html>")
        elif path == "/item":
            item_id = params.get("id", "")
            if "'" in item_id:
                self._send(500, "You have an error in your SQL syntax near '" + item_id + "'")
            else:
                self._send(200, f"<html><body>item {item_id}</body></html>")
        elif path == "/redirect":
            url = params.get("url", "/")
            self._send(302, "redirecting", {"Location": url})
        else:
            self._send(404, "<html><body>not found</body></html>")

    def do_HEAD(self):
        self.do_GET()

    def do_POST(self):
        self._send(405, "<html><body>method not allowed</body></html>")

    def log_message(self, fmt, *args):
        pass


def make_server(port=0):
    return HTTPServer(("127.0.0.1", port), VulnerableHandler)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    server = make_server(port)
    print(f"vulnerable fixture listening on 127.0.0.1:{server.server_address[1]}")
    server.serve_forever()
