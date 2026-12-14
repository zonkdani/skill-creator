# Symbolic and Numerical Computation Guide

## Engine selection
Run `scripts/check_env.py --json` first. Preference order:
1. SymPy (exact symbolic) → 2. pure-Python exact rational polynomial engine
   (always available) for diff/integrate/solve(linear, quadratic)/gcd/eval.
NumPy/SciPy accelerate arrays and ODEs when present; otherwise pure-Python
RK4 / Simpson / bisection / Gaussian elimination are used and the engine is
reported in every result.

## Exact fallback guarantees
The pure-Python engine uses `fractions.Fraction`, so polynomial arithmetic,
differentiation, and integration are *exact* (no floating point error).
Quadratic roots are returned as floats with the exact discriminant recorded —
report them with the exact discriminant, not as if exact.

## Numerical verification patterns
- ODE vs closed form: integrate dy/dt=y and compare to e^t (see
  `assets/examples/exp-rk4-exp-growth.json`).
- Monte Carlo vs true value: check |estimate − π| ≤ k·σ (σ = 4/√n).
- Root finding: report the residual f(root).
- Linear solve: report the residual ‖Ax − b‖.

## Safe expression evaluation
CLI expressions are parsed with `ast` and restricted to arithmetic operators
and whitelisted `math` functions. Raw `eval` is never used on input.
