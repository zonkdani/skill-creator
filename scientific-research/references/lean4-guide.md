# Lean 4 Formal Theorem Proving Guide

## When to use
Use Lean 4 when a claim should be *proven*, not just tested: arithmetic
identities, properties of algorithms, protocol invariants.

## Workflow
1. Write the theorem and proof in a `.lean` file (start from the examples
   below).
2. Run `python3 scripts/lean_verify.py --proof-file theorem.lean`.
3. If Lean 4 is installed, the real compiler output decides: `proven` only
   when `lean` exits 0 with no errors. If Lean is not installed, the proof is
   saved and marked `not-executed` — never claim a proof that did not compile.

## Starter theorems
```lean
-- commutativity of addition on naturals
theorem add_comm_demo (a b : Nat) : a + b = b + a := by
  exact Nat.add_comm a b

-- a simple induction
example (n : Nat) : n + 0 = n := by
  exact Nat.add_zero n
```

## Z3 complement
For arithmetic/logic claims over bounded integers, `scripts/z3_verify.py`
checks validity by negating the claim and requiring UNSAT. Use both: Z3 for
finite-domain arithmetic, Lean for structural/inductive proofs.
