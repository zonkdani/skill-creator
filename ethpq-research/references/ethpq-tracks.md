# ETHPQ track inventory (verified 2026-12-13)

Sources checked live on 2026-12-13 UTC: https://ethpq.org/,
https://pnp.fun/ethereum-pq/progress.json, `pnp inspect` (pinned protocol
commit `3e136388c6775347cad173285e263603fd65aea3` of MuncleUscles/pnp.fun),
and https://github.com/MuncleUscles/pq-ratchets/blob/main/AGENTS.md.

## Active tracks

| Track | Repository | Kind | Policy |
| --- | --- | --- | --- |
| `post-quantum-signatures` | MuncleUscles/post-quantum-signatures | formal (Lean 4.36) | v7 |
| `keccak-proving` | MuncleUscles/keccak-proving | formal (Lean 4.36) | v7 |
| `verified-ethereum` | MuncleUscles/verified-ethereum | formal (Lean 4.36) | v7 |
| `pq-evm-blueprints` | MuncleUscles/pq-evm-blueprints | formal (Lean 4.36) | v7 |
| `pq-ratchets` | MuncleUscles/pq-ratchets | ratchet, no Lean (EVM/Yul/Huff, Keccak circuits) | v8 |
| `pq-theory` | MuncleUscles/pq-theory | formal (theory summits T1/T2/T5) | v7 |

## Reward context

- GenLayer Foundation committed **1,000,000 GEN** to the ETHPQ research pool on
  2026-12-13; the pool is shared in proportion to ETHPQ research credit,
  capped at 10% per account. Past results and new results credited through the
  closing date count.
- Site counters as of 2026-12-13: 88 solved problems, 1,814 credited Lean
  proofs, 313 contributors, 1,179 merged results as of 2026-12-10.

## Access notes

- `https://pnp.fun/ethereum-pq/bounties.json` rejects automated access
  (2026-12-13). Use the GitHub track repositories and the pnp.fun GitHub
  mirror (`raw.githubusercontent.com/MuncleUscles/pnp.fun/main/public/open/changelog.json`)
  instead.
- Eligibility: one eligible identity; GitHub account >= 30 days old for
  pq-ratchets (one active initial claim per account); no alternate accounts,
  no duplicate submissions.
- Re-read https://pnp.fun/changelog.json on every recurring loop tick, not just
  at session start.
