# Integrating With Other Skills

When these skills are installed alongside scientific-research, compose them:

- **tool-builder** — use it to wrap external scientific tools (e.g. a
  remote compute service or a local Lean/Z3 install) as callable tools, then
  reference them from experiment specs. scientific-research never assumes
  a tool exists; it checks the environment first.
- **dynamic-tool-selection** — route each experiment step to the cheapest
  capable engine (pure-Python fallback vs SymPy vs Z3 vs Lean) based on what
  `check_env.py` reports.
- **skill-creator** — scaffold follow-up skills for recurring research
  workflows (e.g. a domain-specific benchmark skill) using its
  validate/audit/package pipeline.
- **self-healing** — when an experiment fails, let self-healing diagnose the
  concrete error (missing module, bad seed, timeout) and retry with a fixed
  environment instead of guessing.
- **ethpq-research** — when the research target is post-quantum cryptography,
  delegate PQ-specific protocol analysis to ethpq-research and use
  scientific-research's `crypto_research.py` for executable primitive checks
  (hash-based signatures, Merkle proofs, toy LWE) in authorized,
  defensive settings.

## Rule
Integration is optional: every capability in this skill works standalone.
Optional integrations must be detected, never assumed.
