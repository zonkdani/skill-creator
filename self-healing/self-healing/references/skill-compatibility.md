# Compatibility with Installed Skills

Before installing or modifying anything, check coexistence:

1. Run `scripts/env_detect.py --skills-root <skills-dir> --json`. It lists
   every installed skill (directory with a `SKILL.md`) and flags any that
   declare the name `self-healing` or occupy its directory — a conflict must
   be resolved by the user, never by overwriting the existing skill.
2. Validate this skill with the host's validator
   (`skill-creator/scripts/validate_skill.py self-healing/`) and the security
   auditor (`skill-creator/scripts/audit_skill.py self-healing/`) before
   packaging.
3. This skill adds no dependencies (stdlib only) and no network calls, so it
   does not change the host's requirements. It writes only to its own
   `.self-healing/` state directory inside the current working directory.
4. Never modify, move, or delete another skill to make room; report the
   conflict and ask the user.
