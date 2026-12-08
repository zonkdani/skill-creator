# Smart Contract Security Review (e.g. Immunefi programs)

Scope guard applies identically: only contracts listed in scope may be
analyzed, and active testing (forked mainnet tests, transactions) requires
the active-testing authorization gate.

## Review checklist

1. **Access control** — missing or incorrect `onlyOwner`/role checks on
   privileged functions; unprotected `selfdestruct`; default visibility.
2. **Reentrancy** — external calls before state updates (checks-effects-
   interactions); use of `call` with value; missing reentrancy guards.
3. **Arithmetic** — unchecked math on older compilers; overflow/underflow in
   token math; unsafe casting.
4. **Oracle manipulation** — reliance on manipulable price oracles; spot
   price instead of TWAP; single-source liquidity pairs.
5. **Input validation** — unvalidated user input on swaps, mints, withdrawals.
6. **Flash-loan / economic attacks** — governance attacks, vote buying,
   reward calculation exploits.
7. **Logic errors** — incorrect accounting, off-by-one in loops, wrong
   comparison operators, uninitialized storage.
8. **Upgradeability** — uninitialized proxies, storage layout collisions,
   unprotected initializer functions.
9. **Key management** — exposed private key handling in deployment scripts,
   hardcoded credentials in the repo (see `scan-source`).
10. **External calls** — trusting return values of arbitrary external
    contracts; unbounded loops over external data.

## Validation

Prefer local fork testing (Hardhat/Foundry fork or the bundled loopback
fixtures) with benign transactions. Never test against production contracts
with real funds. Record every step in the progress log and attach evidence
hashes before drafting an Immunefi report.
