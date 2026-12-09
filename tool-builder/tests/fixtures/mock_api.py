#!/usr/bin/env python3
"""Loopback-only mock API fixture for tool-builder tests. Binds 127.0.0.1."""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

CITIES = {
    "paris": {"city": "Paris", "country": "FR", "population": 2140526},
    "tokyo": {"city": "Tokyo", "country": "JP", "population": 13960000},
    "london": {"city": "London", "country": "GB", "population": 8908081},
}

ITEMS = [{"id": i, "name": n} for i, n in
         enumerate(["alpha", "bravo", "charlie", "delta", "echo"], 1)]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, code, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            self._send(200, {"status": "ok"})
            return
        if parsed.path == "/v1/lookup":
            city = parse_qs(parsed.query).get("city", [""])[0].lower()
            if city in CITIES:
                self._send(200, {"ok": True, "result": CITIES[city]})
            else:
                self._send(404, {"ok": False, "error": "unknown city '%s'" % city})
            return
        if parsed.path == "/v1/items":
            query = parse_qs(parsed.query)
            offset = int(query.get("offset", ["0"])[0])
            limit = int(query.get("limit", ["2"])[0])
            page = ITEMS[offset:offset + limit]
            nxt = offset + len(page) if offset + len(page) < len(ITEMS) else None
            self._send(200, {"items": page, "next_offset": nxt, "total": len(ITEMS)})
            return
        self._send(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length).decode("utf-8", "replace") if length else "{}"
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            self._send(400, {"ok": False, "error": "bad json"})
            return
        if urlparse(self.path).path == "/v1/echo":
            self._send(200, {"ok": True, "echo": data})
            return
        self._send(404, {"ok": False, "error": "not found"})


def make_server(port=0):
    return HTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    server = make_server(8765)
    print("mock api on 127.0.0.1:8765")
    server.serve_forever()
