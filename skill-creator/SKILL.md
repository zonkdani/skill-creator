---
name: skill-creator
description: >-
  Create, validate, test, audit, package, and improve custom Agent Skills that
  follow the Anthropic Agent Skills specification. Use when the user wants to
  build a new skill from natural language instructions, generate a valid
  SKILL.md with YAML frontmatter plus supporting scripts, references, and
  assets, read official documentation and GitHub repositories for research,
  validate and test generated skills, diagnose errors and iterate on existing
  skills, audit dependencies and detect malicious instructions or leaked
  secrets, keep compatibility with the host agent, and optimize token usage
  through progressive disclosure.
license: Apache-2.0
compatibility: >-
  Bundled scripts require Python 3.8+ (standard library only). The host agent
  must support reading files and executing local scripts. No network access is
  required by the bundled scripts.
metadata:
  author: vibe-code
  version: "1.0.0"
---

# Skill Creator

A skill for designing, building, validating, securing, and improving custom
Agent Skills that conform to the [Agent Skills specification](https://agentskills.io/specification).

## Core principles

1. **Progressive disclosure.** Keep `SKILL.md` under 500 lines and under ~5000
   tokens. Move detail into `references/`, executable logic into `scripts/`,
   and static material into `assets/`. The host loads only metadata at startup,
   the full `SKILL.md` on activation, and everything else on demand.
2. **Safety first.** Never read, print, log, or commit secrets (API keys,
   private keys, tokens, credentials). Require explicit user approval before
   any financial transaction or destructive command. Audit every generated
   skill for leaked secrets and malicious instructions before packaging.
3. **Verify before delivery.** Every generated skill must pass
   `scripts/validate_skill.py` and `scripts/audit_skill.py`, and be packaged
   with `scripts/package_skill.py`.

## Workflow

### 1. Capture intent

Turn the user's natural language request into a concrete skill definition:

- What should the skill enable the agent to do?
- When should it trigger (which user phrases or contexts)?
- What is the expected output format?
- Does it need scripts, references, or assets?
- What are the success criteria and test cases?

Confirm the answers with the user before writing files.

### 2. Inspect the host environment

Run `scripts/check_env.py` before generating anything. Do not assume tools are
available. Record Python version and which of git, node, jq, docker, zip are
present, and only generate scripts that match what the host supports.

### 3. Research

When the task requires official documentation or public GitHub repositories,
read the Agent Skills spec (`references/specification.md` is a condensed
copy) and relevant public repos, and capture the key facts into a file under
`references/` so the knowledge is reusable.

### 4. Scaffold and generate

Use `scripts/init_skill.py --name <name> --description "<description>"` to
create the directory structure (`SKILL.md`, `scripts/`, `references/`,
`assets/`). Then write:

- A valid `SKILL.md`: YAML frontmatter (`name`, `description`, optional
  `license`, `compatibility`, `metadata`, `allowed-tools`) followed by concise
  Markdown instructions. See `references/specification.md` for every constraint.
- Supporting scripts in `scripts/` when logic is repetitive or verifiable.
- Focused documents in `references/` for detail the agent loads on demand.
- Templates, schemas, or data files in `assets/`.

Use `assets/templates/SKILL.md.tmpl` as the starting point for new skills.

### 5. Validate

Run `python3 scripts/validate_skill.py <skill-dir>` from this skill's root
(or any skill root). It checks frontmatter syntax, the `name` rules (lowercase
alphanumerics and single hyphens, max 64 chars, matching the directory name),
the `description` length (max 1024 chars), `compatibility` length (max 500),
that referenced files exist, and warns when `SKILL.md` exceeds 500 lines or
~5000 tokens. Fix every error before continuing.

### 6. Test

Build a small set of test prompts that exercise the skill's triggers and
outputs. Run them with the host agent, capture failures, and diagnose:

- Did the skill trigger when it should (and stay silent when it should not)?
- Did the outputs match the expected format?
- Did scripts run cleanly in the host environment?

Use `assets/templates/eval-prompts.md` as a starting template. Iterate:
diagnose the concrete failure, fix the demonstrated cause, re-test.

### 7. Audit security and dependencies

Run `python3 scripts/audit_skill.py <skill-dir>`. It scans every file for
secret patterns (private keys, cloud access keys, tokens, credential
assignments), dangerous command patterns (destructive shell commands, remote
code execution), and instructions that would perform financial transactions or
destructive actions without an approval gate. Also list any third-party
dependencies the generated scripts declare and confirm each is necessary and
trusted. Resolve all high-severity findings before packaging.

### 8. Package

Run `python3 scripts/package_skill.py <skill-dir> -o <name>.zip`. It
re-validates the skill, then produces a clean zip (excluding caches and OS
junk) ready for installation into the host agent's skills directory.

### 9. Save reusable knowledge

After a workflow succeeds, save the reusable parts: working prompt patterns,
validated script templates, and research notes go into the skill's
`references/` (or a shared knowledge skill) so future skills start from proven
material instead of scratch.

## Improving an existing skill

When asked to fix or improve an existing skill: read its `SKILL.md`, run
`validate_skill.py` and `audit_skill.py`, reproduce the reported problem with
a test prompt, fix the root cause (not the symptom), re-validate, and shrink
`SKILL.md` by moving detail into `references/` if it has grown past the
progressive-disclosure budget.

## Bundled resources

- `scripts/check_env.py` — host environment inspection (run first).
- `scripts/init_skill.py` — scaffold a new skill from a name and description.
- `scripts/validate_skill.py` — full spec validation for any skill directory.
- `scripts/audit_skill.py` — secret, malicious-instruction, and dependency audit.
- `scripts/package_skill.py` — validate and zip a skill for installation.
- `references/specification.md` — condensed Agent Skills specification.
- `references/security-checklist.md` — safety and approval-gate checklist.
- `references/testing-guide.md` — how to build evals and diagnose failures.
- `assets/templates/SKILL.md.tmpl` — starter `SKILL.md`.
- `assets/templates/eval-prompts.md` — starter test-prompt template.
