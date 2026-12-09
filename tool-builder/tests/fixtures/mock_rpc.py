#!/usr/bin/env python3
"""Loopback-only mock JSON-RPC fixture for tool-builder v2 tests. Binds 127.0.0.1.

Implements a small EVM surface (eth_chainId, eth_blockNumber, eth_getBalance,
eth_getTransactionReceipt, eth_getTransactionByHash, web3_clientVersion,
net_version) plus mock_list for pagination, with batch support.
"""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer

CHAIN_ID = "0x38"
BLOCK = "0x83e787d"
BALANCE_WEI = 426870916582533
RECEIPT_TX = "0x" + "ab" * 32
RECEIPT = {
    "status": "0x1",
    "blockNumber": "0x83e0000",
    "gasUsed": "0x236a1",
    "from": "0x55cf58e0fad43a00f550660002a38b0f426a0a33",
    "to": "0x5ad65ec2e74684317f31550ec0178262aa939d85",
    "contractAddress": None,
}
TX = {
    "from": "0x55cf58e0fad43a00f550660002a38b0f426a0a33",
    "to": "0x5ad65ec2e74684317f31550ec0178262aa939d85",
    "value": "0x0",
}
ITEMS = [{"id": i, "name": n} for i, n in
         enumerate(["alpha", "bravo", "charlie", "delta", "echo"], 1)]


class RpcMethodError(Exception):
    pass


def handle_call(call):
    method = call.get("method")
    params = call.get("params", [])
    if method == "eth_chainId":
        return CHAIN_ID
    if method == "eth_blockNumber":
        return BLOCK
    if method == "web3_clientVersion":
        return "MockGeth/v1.0.0"
    if method == "net_version":
        return "56"
    if method == "eth_getBalance":
        return hex(BALANCE_WEI)
    if method == "eth_getTransactionReceipt":
        return RECEIPT if params and params[0] == RECEIPT_TX else None
    if method == "eth_getTransactionByHash":
        return TX if params and params[0] == RECEIPT_TX else None
    if method == "mock_list":
        offset = params[0] if len(params) > 0 else 0
        limit = params[1] if len(params) > 1 else 2
        page = ITEMS[offset:offset + limit]
        nxt = offset + len(page) if offset + len(page) < len(ITEMS) else None
        return {"items": page, "next": nxt}
    raise RpcMethodError(method)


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

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length).decode("utf-8", "replace") if length else "{}"
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            self._send(400, {"jsonrpc": "2.0", "id": None,
                             "error": {"code": -32700, "message": "parse error"}})
            return
        calls = data if isinstance(data, list) else [data]
        responses = []
        for call in calls:
            try:
                result = handle_call(call)
                responses.append({"jsonrpc": "2.0", "id": call.get("id"), "result": result})
            except RpcMethodError as exc:
                responses.append({"jsonrpc": "2.0", "id": call.get("id"),
                                  "error": {"code": -32601, "message": "method not found: %s" % exc}})
        self._send(200, responses if isinstance(data, list) else responses[0])


def make_server(port=0):
    return HTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    server = make_server(8766)
    print("mock rpc on 127.0.0.1:8766")
    server.serve_forever()
