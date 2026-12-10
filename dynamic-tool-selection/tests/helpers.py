#!/usr/bin/env python3
"""Shared helpers for the dynamic-tool-selection tests."""

import json
import os
import stat
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

SKILL_MD = """---
name: {name}
description: >-
  {description}
license: Apache-2.0
---

# {name}

Body text.
"""


def make_skill(skills_root, name, description):
    skill_dir = os.path.join(skills_root, name)
    os.makedirs(os.path.join(skill_dir, "scripts"), exist_ok=True)
    with open(os.path.join(skill_dir, "SKILL.md"), "w", encoding="utf-8") as fh:
        fh.write(SKILL_MD.format(name=name, description=description))
    with open(os.path.join(skill_dir, "scripts", "helper.py"), "w", encoding="utf-8") as fh:
        fh.write("#!/usr/bin/env python3\nprint('helper')\n")
    return skill_dir


def make_executable(dir_path, name, body):
    path = os.path.join(dir_path, name)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("#!/bin/sh\n" + body + "\n")
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def cli_cap(name, path, keywords=None, categories=None, tokens=100):
    return {
        "id": f"cli:{name}",
        "kind": "cli",
        "name": name,
        "description": f"test tool {name}",
        "keywords": keywords or [name],
        "categories": categories or ["cli"],
        "path": path,
        "permissions": ["exec"],
        "cost": {"tokens": tokens},
        "metadata": {"source": "test"},
    }


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh)
    return path


class TempDirCase:
    """Mixin providing a fresh temp dir per test."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()
