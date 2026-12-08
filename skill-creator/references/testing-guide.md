# Testing and Diagnosing Skills

## Build a test set

Create 3-8 prompts that cover:

- Positive triggers: phrasings that SHOULD activate the skill.
- Negative triggers: phrasings that should NOT activate it.
- Edge cases: empty input, malformed input, very large input, missing files.
- Output checks: exact format, required fields, file artifacts.

Record each prompt, the expected behavior, and the observed behavior in a
table (see `assets/templates/eval-prompts.md`).

## Run and diagnose

1. Run each prompt with the host agent and the skill installed.
2. For each failure, identify the concrete cause:
   - Trigger failure → improve the `description` keywords.
   - Wrong output → fix instructions or scripts; re-run.
   - Script error → reproduce locally, read the error, fix the cause.
3. Re-run the full set after every fix. Do not guess-fix symptoms.

## Iterate on quality

- If `SKILL.md` exceeds 500 lines or ~5000 tokens, move detail into
  `references/` (progressive disclosure).
- If the skill triggers too often, tighten the description; too rarely, add
  the user's actual phrasings as keywords.
- Save successful prompt patterns into `references/` for reuse.
