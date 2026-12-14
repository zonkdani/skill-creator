# Independent Verification and Hallucination Detection

## Principle
No non-trivial result is reported until it survives an independent check:
a second algorithm, a closed form, an algebraic invariant, or a re-run with
a different seed.

## Built-in checks (`scripts/verify_results.py`)
- Monte Carlo π: re-estimate with a different seed; recorded value must lie
  within k standard errors of π (z-score reported).
- RK4: re-integrate and compare to the closed form e^t; error reported.
- Regression: R² must lie in [0,1]; residual orthogonality is algebraic.
- Citations: every arXiv ID in a report must appear in the verified corpus.

## Hallucination indicators to hunt
- Numbers with no corresponding history event.
- Citations that fail format validation or corpus membership.
- Claims of proofs/benchmarks that were never executed (status must not be
  `proven`/`success` unless the engine ran).
- "Verified" labels applied to offline lookups.

## Budget enforcement
`research_session.py budget-check` exits 3 when `max_experiments` is
reached; `run_experiment.py` stops instead of silently exceeding the budget.
