# Research Methodology: Hypothesis Generation and Falsification

## From question to hypothesis
1. Restate the user's question as a measurable claim (a statistic, an identity,
   a convergence rate, an inequality, a protocol property).
2. Write the hypothesis H and its negation as an explicit, computable predicate.
3. Define the falsification criterion *before* running anything: the observation
   that would refute H.
4. Fix the resource budget (max experiments, wall-clock, seed) in the session.

## Active falsification
- Prefer searches that can *disprove*: counterexample search over a bounded
  space (`scripts/algorithms.py counterexample`), UNSAT/SAT checks with the
  negated claim (`scripts/z3_verify.py`), adversarial inputs for crypto
  (tampered messages, forged signatures — rejected by construction).
- Report negative results in the report; a session with no falsification
  attempt is not complete research.

## Reproducibility protocol
- One declarative JSON spec per experiment; fixed seeds inside the spec.
- Append-only history: every run (success, failure, falsification) is recorded.
- Independent verification with a second method before reporting
  (`scripts/verify_results.py`).
- Reports state exactly which claims were executed, verified, or left
  unverified.

## Resource budgets
- Default: respect `session.json` budget; `run_experiment.py` refuses to run
  once `max_experiments` is reached.
- The agent must ask the user before exceeding a declared budget, submitting
  anything publicly, or spending money on computation.
