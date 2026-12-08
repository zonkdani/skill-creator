#!/usr/bin/env python3
"""Validate a skill and package it as a clean zip ready for installation."""

import argparse
import os
import sys
import zipfile

SKIP_DIRS = {"__pycache__", ".git", ".venv", "node_modules", ".DS_Store"}
SKIP_SUFFIXES = (".pyc", ".pyo", ".DS_Store")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from validate_skill import validate


def package(skill_dir, output):
    skill_dir = os.path.abspath(skill_dir)
    dir_name = os.path.basename(skill_dir)
    errors, warnings, _ = validate(skill_dir)
    if errors:
        print("Validation failed; refusing to package:", file=sys.stderr)
        for err in errors:
            print(f"  ERROR {err}", file=sys.stderr)
        return None, errors

    if not output:
        output = os.path.join(os.path.dirname(skill_dir), f"{dir_name}.zip")
    output = os.path.abspath(output)

    written = []
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, dirs, files in os.walk(skill_dir):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for fname in sorted(files):
                if fname in SKIP_DIRS or fname.endswith(SKIP_SUFFIXES):
                    continue
                full = os.path.join(root, fname)
                arc = os.path.join(dir_name, os.path.relpath(full, skill_dir))
                zf.write(full, arc)
                written.append(arc)
    return output, written


def main():
    parser = argparse.ArgumentParser(description="Package a validated skill as a zip.")
    parser.add_argument("skill_dir", help="Path to the skill directory")
    parser.add_argument("-o", "--output", help="Output zip path (default: <skill-dir>.zip next to the skill)")
    parser.add_argument("--force", action="store_true", help="Package even if validation reports errors")
    args = parser.parse_args()

    if not os.path.isdir(args.skill_dir):
        print(f"error: '{args.skill_dir}' is not a directory", file=sys.stderr)
        return 2

    if args.force:
        skill_dir = os.path.abspath(args.skill_dir)
        dir_name = os.path.basename(skill_dir)
        output = os.path.abspath(args.output) if args.output else os.path.join(os.path.dirname(skill_dir), f"{dir_name}.zip")
        written = []
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as zf:
            for root, dirs, files in os.walk(skill_dir):
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
                for fname in sorted(files):
                    if fname.endswith(SKIP_SUFFIXES):
                        continue
                    full = os.path.join(root, fname)
                    arc = os.path.join(dir_name, os.path.relpath(full, skill_dir))
                    zf.write(full, arc)
                    written.append(arc)
    else:
        output, written = package(args.skill_dir, args.output)
        if output is None:
            return 1

    print(f"Packaged {len(written)} files -> {output}")
    for arc in written:
        print(f"  {arc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
