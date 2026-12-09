# JSON-RPC Tool Generation (v2)

A v2 action with `"kind": "jsonrpc"` builds a JSON-RPC 2.0 envelope and
unwraps `result`. This is the first-class way to build RPC clients (EVM,
Substrate, any JSON-RPC service) without hand-writing request code.

```json
{
  "name": "chain-id",
  "kind": "jsonrpc",
  "rpc_method": "eth_chainId",
  "rpc_params": [],
  "transform": "chain_id_info"
}
```

```json
{
  "name": "balance",
  "kind": "jsonrpc",
  "rpc_method": "eth_getBalance",
  "rpc_params": ["{address}", "latest"],
  "requires": ["address"],
  "transform": "balance_info"
}
```

## How it works

- The generated tool POSTs `{"jsonrpc": "2.0", "method": <rpc_method>,
  "params": <rpc_params>, "id": 1}` to the action's `endpoint` (or the spec's
  default `endpoint`).
- `rpc_params` entries are strings with `{param}` placeholders, resolved
  against the tool input (bare names resolve to input parameters).
- A JSON-RPC `error` object in a 200 response becomes a structured tool
  error (`{"ok": false, "error": {"code": "tool_error", ...}}`); a missing
  `result` field is a malformed-response error.
- `result_path` / `fields` parsing and `transform` apply to the unwrapped
  `result`, exactly as for HTTP actions.

## Batch requests

An action with `"batch": {"enabled": true, "max_items": N}` takes an `items`
array. For JSON-RPC actions the items are sent as **one** batched request
(a JSON array of envelopes); the response is a list of results in order.
For HTTP actions the calls are repeated per item. The result is
`{"items": [...], "count": N}` with each item parsed/transformed the same
way as a single call. More than `max_items` items is a validation error.

```json
{"action": "balances", "items": [{"address": "0x..."}, {"address": "0x..."}]}
```

## Pagination over JSON-RPC

Pagination works for JSON-RPC actions too: the pagination `param` is
substituted into `rpc_params` (e.g. `["{offset}", 50]`), and `result_path` /
`next_path` are read from each page's unwrapped result. See
[tool-spec.md](tool-spec.md) for the pagination block.

## Read-only by default

JSON-RPC actions can only call the methods listed in the spec. The generator
never adds signing or sending methods, and the generated tool contains no
private-key handling. If an action needs a mutating method (e.g.
`eth_sendTransaction`), say so explicitly in the spec and the audit: the
skill's approval gates apply, and the user must approve that action before
it is generated. The bundled `blockchain-rpc-checker` v2 spec
(`assets/examples/blockchain_rpc_checker_v2_spec.json`) is read-only:
`eth_chainId`, `eth_blockNumber`, `net_version`, `web3_clientVersion`,
`eth_getBalance`, `eth_getTransactionReceipt`, `eth_getTransactionByHash`.

## Testing

`tests/fixtures/mock_rpc.py` is a loopback JSON-RPC server (binds 127.0.0.1)
implementing a small EVM surface plus `mock_list` for pagination and batch
support. Start it on port 8766 and point the spec's endpoint at it; the
skill's test suite (`tests/test_v2.py`) does exactly this.
