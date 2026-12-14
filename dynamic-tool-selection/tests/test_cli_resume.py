#!/usr/bin/env python3
"""Tests for CLI --run-id / --resume: without an explicit run id, --resume
can never find an earlier checkpoint (each run gets a fresh random id)."""

import os
import unittest

from helpers import TempDirCase, write_json

import dts


class TestCliResume(TempDirCase, unittest.TestCase):
    def test_resume_with_explicit_run_id_skips_completed_steps(self):
        cfg_path = write_json(os.path.join(self.dir, "cfg.json"), {
            "state_dir": os.path.join(self.dir, "state"),
            "skills_dirs": [],
            "cli_allowlist": ["echo"],
            "mcp_config_paths": [],
        })
        wf_path = write_json(os.path.join(self.dir, "wf.json"), {
            "name": "r",
            "steps": [{"id": "a", "command": ["echo", "hi"]}],
        })
        rc1 = dts.main(["--config", cfg_path, "run", "--workflow", wf_path,
                        "--run-id", "abc123"])
        self.assertEqual(rc1, 0)
        log = os.path.join(self.dir, "state", "logs", "abc123.jsonl")
        with open(log, encoding="utf-8") as fh:
            attempts1 = sum(1 for line in fh if "step_attempt" in line)
        self.assertEqual(attempts1, 1)
        rc2 = dts.main(["--config", cfg_path, "run", "--workflow", wf_path,
                        "--resume", "--run-id", "abc123"])
        self.assertEqual(rc2, 0)
        with open(log, encoding="utf-8") as fh:
            attempts2 = sum(1 for line in fh if "step_attempt" in line)
        # Resume must not re-execute the completed step.
        self.assertEqual(attempts2, attempts1)
