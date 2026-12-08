#!/usr/bin/env python3
"""Scaffold a new Agent Skill directory from a name and description."""

import argparse
import os
import re
import sys

NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

TEMPLATE = """---
name: {name}
description: >-
  {description}
license: Apache-2.0
metadata:
  author: {author}
  version: "0.1.0"
---

# {title}

One-paragraph overview of what this skill does.

## Instructions

Step-by-step guidance for the agent.

## Resources

- `references/` — detail loaded on demand
- `scripts/` — executable helpers
- `assets/` — templates and static resources
"""


def valid_name(name):
    return bool(name) and len(name) <= 64 and bool(NAME_RE.match(name))


def main():
    parser = argparse.ArgumentParser(description="Scaffold a new Agent Skill.")
    parser.add_argument("--name", required=True, help="Skill name (lowercase, hyphens, max 64 chars)")
    parser.add_argument("--description", required=True, help="What the skill does and when to use it (max 1024 chars)")
    parser.add_argument("--parent", default=".", help="Directory in which to create the skill folder")
    parser.add_argument("--author", default="unknown", help="Author name for metadata")
    args = parser.parse_args()

    if not valid_name(args.name):
        print(
            "error: invalid name. Use lowercase letters, numbers, and single hyphens; "
            "1-64 chars; no leading/trailing hyphen.",
            file=sys.stderr,
        )
        return 2
    if not (1 <= len(args.description) <= 1024):
        print("error: description must be 1-1024 characters.", file=sys.stderr)
        return 2

    skill_dir = os.path.join(os.path.abspath(args.parent), args.name)
    if os.path.exists(skill_dir):
        print(f"error: '{skill_dir}' already exists", file=sys.stderr)
        return 2

    for sub in ("scripts", "references", "assets"):
        os.makedirs(os.path.join(skill_dir, sub), exist_ok=True)

    title = args.name.replace("-", " ").title()
    description_wrapped = "\n  ".join(args.description[i:i + 90] for i in range(0, len(args.description), 90))
    content = TEMPLATE.format(
        name=args.name,
        description=description_wrapped,
        author=args.author,
        title=title,
    )
    with open(os.path.join(skill_dir, "SKILL.md"), "w", encoding="utf-8") as fh:
        fh.write(content)

    print(f"Created skill scaffold at {skill_dir}")
    print("Next: edit SKILL.md, add scripts/references/assets, then run:")
    print(f"  python3 scripts/validate_skill.py {skill_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
