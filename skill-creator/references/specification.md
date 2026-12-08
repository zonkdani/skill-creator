# Agent Skills Specification (condensed reference)

Source: https://agentskills.io/specification — keep this file in sync when the
spec changes.

## Directory structure

```
skill-name/
├── SKILL.md          # Required: metadata + instructions
├── scripts/          # Optional: executable code
├── references/       # Optional: documentation loaded on demand
├── assets/           # Optional: templates, resources
└── ...               # Any additional files or directories
```

## SKILL.md format

YAML frontmatter followed by a Markdown body.

### Frontmatter fields

| Field           | Required | Constraints |
| --------------- | -------- | ----------- |
| `name`          | Yes      | 1-64 chars; lowercase letters, numbers, hyphens only; no leading/trailing hyphen; no consecutive hyphens; must match the parent directory name |
| `description`   | Yes      | 1-1024 chars; describes what the skill does AND when to use it; include trigger keywords |
| `license`       | No       | License name or reference to a bundled license file |
| `compatibility` | No       | 1-500 chars; environment requirements (product, packages, network) |
| `metadata`      | No       | Map of string keys to string values |
| `allowed-tools` | No       | Space-separated pre-approved tools (experimental) |

### Progressive disclosure

1. **Metadata** (~100 tokens): `name` + `description` loaded at startup for all skills.
2. **Instructions** (< 5000 tokens recommended, keep `SKILL.md` under 500 lines): full body loaded on activation.
3. **Resources** (as needed): files in `scripts/`, `references/`, `assets/` loaded only when required.

### File references

Use relative paths from the skill root, one level deep from `SKILL.md`:

```
See [the reference guide](references/REFERENCE.md).
Run scripts/extract.py
```

### Validation

Validate with the reference library: `skills-ref validate ./my-skill`
or the bundled `scripts/validate_skill.py`.
