# pq-ratchets condensed guide (Policy v8, verified 2026-12-13)

Source: https://github.com/MuncleUscles/pq-ratchets/blob/main/AGENTS.md
Read the upstream AGENTS.md anew each session; this file is a condensed,
dated snapshot.

## What the track is

Quantitative ratchets (`equivalence-ratchet-v1`) on a `ResearchV6` ledger.
You submit optimized EVM runtime bytecode (Yul, Huff, Solidity) or a Keccak
circuit. A pinned isolated checker proves the artifact equivalent to the
pinned reference and measures one integer metric; the contract moves the
frontier only when you beat the live best by the enrolled minimum step.
No Lean required.

## Pinned configuration (2026-12-13)

- Protocol/verifier and PnP client: `MuncleUscles/pnp.fun` @
  `3e136388c6775347cad173285e263603fd65aea3` (from
  `.open-math/open.json` and `.open-math/wallet-intake.json`).
- Compiler: solc `0.8.37+commit.f401782d`, `--evm-version prague`,
  `--metadata-hash none --no-cbor-metadata`; every rung must rebuild
  byte-for-byte from single-file source plus a `compiler` block.
- Studionet: chain ID **61999**, RPC `https://studio.genlayer.com/api`,
  faucet via `sim_fundAccount` (testnet only, 1 test GEN for fees).
- Ledger contract: `0xb8b9102Db3777C43113046E4470e33e5fa358A53`.

## Target epochs

- **Epoch 3** — active-main upstream-pinned targets (`require_source`,
  `enforce_spdx: MIT`, `max_codesize`): ethfalcon NTT/INV/normalize/core
  (n=512), ethdilithium NTT/INV/bitunpack (n=256), leanpcs GF(2^128)
  mulfield-coset8 and privacy-piop-sumcheck, leansphincs 144-bit WOTS+C leaf.
- **Epoch 2** — upstream-pinned production targets incl. packed ML-DSA
  kernels and the staged `keccak-f1600-24r-evm` (SAT-proved stage cuts,
  CaDiCaL + Z3).
- **Epoch 1** — synthetic calibration kernels (n=64 NTT+norm, FORS/WOTS,
  WHIR fold, 3-round Keccak slice). `keccak24` is closed (proved tight, PR #8).

Live frontier on 2026-12-13 ranges from 3,655 gas (`shake256-keccak-perm-evm`)
to 199,529 gas (`ethfalcon-core-evm`); check `pnp list` and open PRs before
choosing — the frontier moves daily and many PRs compete on the same targets.

## Anti-farming rules

- Non-formal `research-note`s: at most 1 credited note per GitHub account per
  track (75 points at most); submit further work as ratchet artifacts.
- Splitting one improvement across several PRs earns 0 points after the first
  credited installment.

## Submission flow (5 steps)

1. Write the candidate; check open PRs (`gh pr list -R MuncleUscles/pq-ratchets
   --state open --base research`) and `pnp list 0 10` first — the frontier is
   the live best, not the baseline.
2. Scaffold: `pnp ratchet-init TARGET_ID PUBLIC_WALLET [SLUG]` writes
   `research/submissions/<slug>.json` and `research/artifacts/<slug>.json`.
3. Check locally: `pnp check research/submissions/<slug>.json` (static checks;
   with python3 + z3-solver + anvil it also runs the local-dev equivalence and
   metric checker — a diagnostic, never production evidence).
4. Commit exactly the two new files, open a non-draft PR against
   `MuncleUscles/pq-ratchets:research`, run `pnp preflight PR_NUMBER --wait`
   (hosted pinned checker, zero wallet signature, zero Studio gas, up to ~26
   minutes).
5. After preflight passes: `pnp sign PR_NUMBER <record> > claim.md`, post the
   claim unmodified as a PR comment within nine minutes, then
   `pnp submit COMMENT_ID` (preview) and `--send` from the funded Studionet
   wallet. Follow `pnp status PR_NUMBER`.

## Size limits

Submission record <= 16,000 UTF-8 bytes; raw artifact 3..50,331,648 bytes;
EVM runtime code 1..24,576 bytes; `source` <= 65,536 chars. Only the
artifact SHA-256 and a bounded `ratchet-summary-v1` (<= 32,768 bytes) go
on chain.
