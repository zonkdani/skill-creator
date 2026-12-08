#!/usr/bin/env python3
"""Validate a skill directory against the Agent Skills specification."""

import argparse
import os
import re
import sys

NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
FRONTMATTER_FIELDS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)#\s]+)\)")


def parse_frontmatter(text):
    if not text.startswith("---"):
        raise ValueError("SKILL.md must start with a '---' frontmatter delimiter")
    lines = text.splitlines()
    if lines[0].strip() != "---":
        raise ValueError("SKILL.md must start with a '---' frontmatter delimiter")
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        raise ValueError("frontmatter closing '---' not found")
    fm_lines = lines[1:end]
    body = "\n".join(lines[end + 1:])

    fields = {}
    current_key = None
    for raw in fm_lines:
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if raw[0] in (" ", "\t") and current_key:
            if not isinstance(fields.get(current_key), dict):
                fields[current_key] = {}
            parts = raw.strip().split(":", 1)
            if len(parts) == 2:
                fields[current_key][parts[0].strip()] = parts[1].strip().strip('"').strip("'")
            continue
        if raw.startswith(">-") or raw.startswith("|"):
            continue
        if ":" in raw:
            key, _, value = raw.partition(":")
            key = key.strip()
            value = value.strip()
            if value in ("", ">-", "|", ">", "|-"):
                fields[key] = ""
                current_key = key
            else:
                fields[key] = value.strip('"').strip("'")
                current_key = None
    return fields, body


def collect_folded(fm_lines):
    return fm_lines


def validate(skill_dir):
    errors = []
    warnings = []
    skill_dir = os.path.abspath(skill_dir)
    dir_name = os.path.basename(skill_dir.rstrip(os.sep))

    skill_md = os.path.join(skill_dir, "SKILL.md")
    if not os.path.isfile(skill_md):
        errors.append("SKILL.md is missing")
        return errors, warnings, None

    with open(skill_md, encoding="utf-8") as fh:
        text = fh.read()

    try:
        fields, body = parse_frontmatter(text)
    except ValueError as exc:
        errors.append(f"frontmatter: {exc}")
        return errors, warnings, None

    raw_fm = text.split("---")[1] if text.startswith("---") else ""
    description_raw = extract_multiline_value(text, "description")

    name = fields.get("name", "")
    if not name:
        errors.append("frontmatter: 'name' is required")
    else:
        if not (1 <= len(name) <= 64):
            errors.append(f"name '{name}' must be 1-64 characters")
        if not NAME_RE.match(name):
            errors.append(
                f"name '{name}' must be lowercase alphanumerics and single hyphens, "
                "not starting/ending with a hyphen"
            )
        if name != dir_name:
            errors.append(f"name '{name}' must match the parent directory name '{dir_name}'")

    if not fields.get("description") and not description_raw:
        errors.append("frontmatter: 'description' is required")
    else:
        desc = description_raw or fields.get("description", "")
        if not (1 <= len(desc) <= 1024):
            errors.append(f"description must be 1-1024 characters (got {len(desc)})")

    compat = fields.get("compatibility", "")
    if compat and len(compat) > 500:
        errors.append(f"compatibility must be at most 500 characters (got {len(compat)})")

    unknown = set(fields) - FRONTMATTER_FIELDS
    for key in sorted(unknown):
        warnings.append(f"unknown frontmatter field '{key}'")

    metadata = fields.get("metadata")
    if metadata is not None and not isinstance(metadata, dict):
        errors.append("metadata must be a mapping of string keys to string values")
    elif isinstance(metadata, dict):
        for k, v in metadata.items():
            if not isinstance(k, str) or not isinstance(v, str):
                errors.append(f"metadata entry '{k}' must map strings to strings")

    body_lines = [ln for ln in body.splitlines()]
    if len(body_lines) > 500:
        warnings.append(f"SKILL.md body has {len(body_lines)} lines (recommend under 500)")
    est_tokens = (len(body) + len(str(fields))) // 4
    if est_tokens > 5000:
        warnings.append(f"estimated ~{est_tokens} tokens (recommend under 5000); move detail to references/")

    for match in LINK_RE.finditer(body):
        target = match.group(1)
        if target.startswith(("http://", "https://", "mailto:")):
            continue
        if not os.path.exists(os.path.join(skill_dir, target)):
            errors.append(f"broken file reference: {target}")

    for root, dirs, files in os.walk(skill_dir):
        dirs[:] = [d for d in dirs if d not in ("__pycache__", ".git")]
        for fname in files:
            if fname.endswith(".py"):
                path = os.path.join(root, fname)
                with open(path, encoding="utf-8", errors="replace") as fh:
                    first = fh.readline()
                if not first.startswith("#!"):
                    warnings.append(f"script {os.path.relpath(path, skill_dir)} has no shebang line")

    return errors, warnings, {"name": name, "dir": dir_name, "est_tokens": est_tokens}


def extract_multiline_value(text, key):
    lines = text.splitlines()
    try:
        start = next(i for i, ln in enumerate(lines) if ln.strip() == "---")
        end = next(i for i in range(start + 1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        return ""
    collected = []
    active = False
    for ln in lines[start + 1:end]:
        if re.match(rf"^{key}:\s*[>|-]?\s*$", ln) or re.match(rf"^{key}:\s*[>|]", ln):
            active = True
            inline = ln.split(":", 1)[1].strip()
            if inline not in ("", ">", "|", ">-", "|-"):
                collected.append(inline.lstrip(">-| ").strip())
            continue
        if active:
            if ln and not ln[0].isspace():
                active = False
                continue
            if ln.strip():
                collected.append(ln.strip())
    return " ".join(collected)


def main():
    parser = argparse.ArgumentParser(description="Validate a skill directory against the Agent Skills spec.")
    parser.add_argument("skill_dir", help="Path to the skill directory (containing SKILL.md)")
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    args = parser.parse_args()

    if not os.path.isdir(args.skill_dir):
        print(f"error: '{args.skill_dir}' is not a directory", file=sys.stderr)
        return 2

    errors, warnings, info = validate(args.skill_dir)

    import json
    report = {"skill_dir": os.path.abspath(args.skill_dir), "errors": errors, "warnings": warnings, "info": info}
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for err in errors:
            print(f"ERROR   {err}")
        for warn in warnings:
            print(f"WARNING {warn}")
        if info:
            print(f"info: name={info['name']} dir={info['dir']} est_tokens~{info['est_tokens']}")
        if not errors and not warnings:
            print("OK: skill is valid")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
