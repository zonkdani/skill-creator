# blockchain-rpc-checker (v2)

Check EVM JSON-RPC endpoints (read-only, no private key): RPC status, chain ID, latest block, wallet balance, and transaction status. Version 2: multi-action JSON-RPC tool with workflows.

- Language: `python` (v2 multi-action)
- Default endpoint: `https://bsc-dataseed.binance.org/`
- Timeout: 30s, retries: 3, max response: 1048576 bytes
- Auth: none.


## Parameters

- `rpc-url` (string): JSON-RPC endpoint URL (default: public BSC endpoint)
- `address` (string): Wallet address (0x + 40 hex chars) for the balance action
- `tx-hash` (string): Transaction hash (0x + 64 hex chars) for the tx-status workflow

## Actions

- `chain-id` (jsonrpc — JSON-RPC `eth_chainId`): JSON-RPC chain id, parsed by chain_id_info.
- `latest-block` (jsonrpc — JSON-RPC `eth_blockNumber`): JSON-RPC latest block number, parsed by block_info.
- `net-version` (jsonrpc — JSON-RPC `net_version`): JSON-RPC network id.
- `client-version` (jsonrpc — JSON-RPC `web3_clientVersion`): JSON-RPC client version string.
- `balance` (jsonrpc — JSON-RPC `eth_getBalance`): Wallet balance (wei + ether), parsed by balance_info.
- `tx-receipt` (jsonrpc — JSON-RPC `eth_getTransactionReceipt`): Transaction receipt (single call). Use the tx-status workflow for pending/not-found handling.
- `tx-by-hash` (jsonrpc — JSON-RPC `eth_getTransactionByHash`): Transaction by hash (pending lookup).

## Workflows

- `status`: Check the RPC endpoint: chain id, network id, client version. (3 steps)
- `tx-status`: Transaction status: receipt first; if no receipt yet, look the transaction up (pending) or report not found. (2 steps)

## Usage

```
python3 tools/blockchain-rpc-checker.py --input '{"action": "chain-id"}'
```

Input may also be piped on stdin. Output is structured JSON:
`{"ok": true, "tool": ..., "action": ..., "data": ...}` or
`{"ok": false, "error": {"code": ..., "message": ...}}`.

Self-test (no network): `python3 tools/blockchain-rpc-checker.py --self-test`.

## Version 2 notes (2026-12-09)

Regenerated as a v2 multi-action tool from
`assets/examples/blockchain_rpc_checker_v2_spec.json`, replacing the
hand-written v1 implementation (registry v1, sha256 `d04ef36a...`, backup kept
in `registry-backups/blockchain-rpc-checker/v1/`; `rollback` restores it).

Differences from v1: action names are hyphenated (`chain-id`, `latest-block`,
`tx-status` instead of `chain_id`, `latest_block`, `tx_status`); `status` and
`tx-status` are workflows (their output is a `steps` map); `status` no longer
reports `latency_ms`. Results are otherwise identical.

Live verification (BSC public endpoint, 2026-12-09): regression 5/5 pass
(chain id 56, latest block 138,313,680, status workflow chain id 56, Car #74
board tx success at block 137487841, Wedyn balance 0.000426870916582533 BNB).
Self-test 11 checks pass, `test_tool.py` unit 4/4, `audit_tool.py` 0 findings.
Cross-chain: point `rpc-url` at any EVM JSON-RPC endpoint (e.g. GIWA Sepolia
`https://sepolia-rpc.giwa.io`, chain 91342).
