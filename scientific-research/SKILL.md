---
name: scientific-research
description: >-
  Perform original, reproducible, computational scientific research: generate
  and falsify hypotheses, solve math problems symbolically and numerically,
  prove theorems in Lean 4, research cryptography and post-quantum schemes,
  discover and benchmark algorithms, run controlled experiments, estimate
  uncertainty, verify citations, checkpoint progress, and generate research
  reports. Use when the user asks to actually compute, prove, simulate,
  analyze, verify, or report on scientific claims rather than merely
  summarize existing work. Never fabricate results, citations, proofs, or
  benchmarks; every reported number must come from an executed computation
  recorded in the session history.
license: Apache-2.0
compatibility: >-
  Core bundled scripts require Python 3.8+ standard library only and run
  offline. Optional integrations are auto-detected and used only when
  installed: SymPy, NumPy, SciPy, Z3 (z3-solver), Lean 4 (lean/lake), and
  Jupyter. Network access is used only for literature lookups and only when
  available; everything degrades gracefully offline. Security research is
  restricted to defensive, educational, and authorized environments.
metadata:
  author: vibe-code
  version: "1.0.0"
---

# Scientific Research

A skill for doing original computational science inside the agent: not
summarizing papers, but producing new, verifiable results. Every claim the
agent makes must be backed by an executed computation, proof, or verified
citation recorded in the persistent session history.

## Core principles

1. **Reproducibility first.** Every experiment runs from a declarative JSON
   spec with fixed seeds, recorded environment, and appended results to an
   append-only history (`scripts/research_session.py`). Re-running a spec
   must reproduce the recorded result within stated tolerances.
2. **Never fabricate.** If a tool, module, or network is unavailable, say so
   and degrade to an implemented fallback or mark the result `unverified`.
   Never invent numbers, citations, proofs, or successful runs.
3. **Falsify, don't confirm.** For every hypothesis, define a falsification
   criterion up front and actively search for counterexamples
   (`scripts/algorithms.py --search-counterexample`). Report negative results.
4. **Verify independently.** Cross-check every non-trivial result with a
   second method or invariant (`scripts/verify_results.py`) before reporting.
5. **Budgets and approvals.** Respect the resource budget in the experiment
   spec. Require explicit user approval before public submissions, paid
   computation, financial transactions, or any destructive action.

## Workflow

### 1. Frame the research question
Turn the user's goal into a written hypothesis with:
- a precise, testable statement,
- a falsification criterion (what observation would refute it),
- a resource budget (max experiments, max wall-clock seconds, seed).
Use `assets/templates/hypothesis.md.tmpl`.

### 2. Check the environment
Run `python3 scripts/check_env.py --json`. It reports Python version and
which optional engines (sympy, numpy, scipy, z3, lean, jupyter) are usable.
Choose the strongest available engine; fall back as needed.

### 3. Discover prior art and verify citations
Use `python3 scripts/literature.py` to search arXiv/Semantic Scholar (when
network is available), validate DOI/arXiv identifiers, parse BibTeX, and
cross-check that each cited work exists and matches its claimed metadata.
Offline, it validates formats and flags anything it cannot verify.

### 4. Compute
- **Symbolic math** — `scripts/symbolic.py`: differentiate, integrate,
  simplify, solve equations, compute limits/GCDs. Uses SymPy when present,
  else a pure-Python polynomial engine (exact rational arithmetic).
- **Numerics/simulation** — `scripts/numerics.py`: Monte Carlo, RK4 ODE
  integration, numerical derivatives/integrals, root finding. NumPy/SciPy
  when present, else pure Python with seeded RNG.
- **Statistics** — `scripts/stats.py`: descriptive stats, confidence
  intervals, Welch t-test, chi-square, regression with R², bootstrap
  uncertainty. Pure Python.
- **Formal proof** — `scripts/lean_verify.py`: check a Lean 4 proof with
  `lean`/`lake` when installed; otherwise emit the proof file and mark it
  `not-executed`. `scripts/z3_verify.py` does the same for Z3/SMT problems.
- **Crypto / post-quantum** — `scripts/crypto_research.py`: hash-based
  signatures (Lamport), Merkle trees, toy LWE lattice schemes, constant-time
  comparison — educational, defensive, authorized contexts only.
- **Algorithms** — `scripts/algorithms.py`: benchmark harness, grid/hill-
  climb optimization, counterexample search over a predicate.

### 5. Run experiments reproducibly
Write an experiment spec (see `assets/schemas/experiment.schema.json` and
`assets/examples/`), then run `python3 scripts/run_experiment.py <spec.json>`.
It executes the computation, verifies it independently, checkpoints the
result into the session history, and refuses to exceed the budget.

### 6. Verify and detect hallucinations
Run `python3 scripts/verify_results.py --history <dir>` to re-derive
recorded results with an independent method, check invariants, validate that
every citation in reports exists in the verified corpus, and flag any number
that cannot be reproduced.

### 7. Report
Run `python3 scripts/report.py --history <dir> -o report.md` to generate a
structured research report (hypothesis, methods, results with uncertainty,
falsification attempts, verification status, reproducibility appendix with
seeds and environment). Hand the report to the user; never submit anywhere
public without explicit approval.

## Session checkpointing
All state lives in a history directory (default `.research-history/`,
override with `--history`). It is an append-only JSONL log plus checkpoints.
Use `scripts/research_session.py` to `init`, `record`, `checkpoint`,
`resume`, and `summary`. Never delete history to hide a failed experiment.

## Integrating with other skills
See `references/integration-skills.md` for how to compose this skill with
`tool-builder`, `dynamic-tool-selection`, `skill-creator`, `self-healing`,
and `ethpq-research` when those are installed.

## Bundled resources
- `scripts/check_env.py` — environment and optional-engine detection.
- `scripts/symbolic.py` — symbolic math (SymPy or pure-Python fallback).
- `scripts/numerics.py` — Monte Carlo, ODEs, numerical calculus.
- `scripts/stats.py` — statistics and uncertainty estimation.
- `scripts/algorithms.py` — benchmarking, optimization, counterexample search.
- `scripts/lean_verify.py` / `scripts/z3_verify.py` — formal verification.
- `scripts/crypto_research.py` — defensive/educational crypto and PQ primitives.
- `scripts/literature.py` — literature discovery and citation verification.
- `scripts/verify_results.py` — independent verification, hallucination checks.
- `scripts/run_experiment.py` — reproducible experiment execution.
- `scripts/research_session.py` — checkpointing and experiment history.
- `scripts/report.py` — automated research report generation.
- `references/` — methodology and per-domain guides.
- `assets/schemas/experiment.schema.json` — experiment spec schema.
- `assets/templates/` — hypothesis, experiment, and report templates.
- `assets/examples/` — runnable example experiments.
- `tests/` — executable test suite (`python3 tests/run_tests.py`).
