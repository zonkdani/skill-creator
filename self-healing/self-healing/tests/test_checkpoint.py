#!/usr/bin/env python3
"""Unit tests for scripts/checkpoint.py."""

import json
import os
import shutil
import sys
import tempfile
import unittest

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SKILL_ROOT, "scripts"))

import checkpoint as ckpt  # noqa: E402


class TestCheckpoint(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.state = os.path.join(self.root, ".self-healing")
        self.f1 = os.path.join(self.root, "config.json")
        self.f2 = os.path.join(self.root, "sub", "script.py")
        os.makedirs(os.path.dirname(self.f2))
        with open(self.f1, "w") as fh:
            fh.write('{"a": 1}')
        with open(self.f2, "w") as fh:
            fh.write("print('v1')\n")

    def tearDown(self):
        self.tmp.cleanup()

    def test_create_and_list(self):
        cp_id = ckpt.create_checkpoint(self.state, [self.f1, self.f2], label="test")
        self.assertTrue(cp_id)
        cps = ckpt.list_checkpoints(self.state)
        self.assertEqual(len(cps), 1)
        self.assertEqual(cps[0]["id"], cp_id)
        self.assertEqual(len(cps[0]["files"]), 2)

    def test_verify_ok(self):
        cp_id = ckpt.create_checkpoint(self.state, [self.f1])
        report = ckpt.verify_checkpoint(self.state, cp_id)
        self.assertTrue(report["all_ok"])

    def test_rollback_restores_content_and_keeps_pre_rollback_backup(self):
        cp_id = ckpt.create_checkpoint(self.state, [self.f1, self.f2], label="before edit")
        with open(self.f1, "w") as fh:
            fh.write('{"a": 2}')
        with open(self.f2, "w") as fh:
            fh.write("print('v2')\n")
        report = ckpt.rollback(self.state, cp_id)
        self.assertEqual(set(report["restored"]), {"config.json", os.path.join("sub", "script.py")})
        with open(self.f1) as fh:
            self.assertEqual(fh.read(), '{"a": 1}')
        with open(self.f2) as fh:
            self.assertEqual(fh.read(), "print('v1')\n")
        pre = os.path.join(self.state, "checkpoints", cp_id, "pre-rollback", "config.json")
        with open(pre) as fh:
            self.assertEqual(fh.read(), '{"a": 2}')

    def test_rollback_unknown_id(self):
        with self.assertRaises(FileNotFoundError):
            ckpt.rollback(self.state, "no-such-id")

    def test_create_missing_file(self):
        with self.assertRaises(FileNotFoundError):
            ckpt.create_checkpoint(self.state, [os.path.join(self.root, "missing.txt")])

    def test_create_empty_file_list(self):
        with self.assertRaises(ValueError):
            ckpt.create_checkpoint(self.state, [])

    def test_refuses_to_checkpoint_state_dir(self):
        kb_file = os.path.join(self.state, "knowledge.json")
        os.makedirs(self.state, exist_ok=True)
        with open(kb_file, "w") as fh:
            fh.write("{}")
        with self.assertRaises(ValueError):
            ckpt.create_checkpoint(self.state, [kb_file])

    def test_nothing_is_deleted(self):
        cp_id = ckpt.create_checkpoint(self.state, [self.f1])
        ckpt.rollback(self.state, cp_id)
        self.assertTrue(os.path.isfile(self.f1))
        self.assertTrue(os.path.isfile(os.path.join(self.state, "checkpoints", cp_id, "checkpoint.json")))

    def test_cli_roundtrip(self):
        import subprocess
        env = dict(os.environ)
        create = subprocess.run(
            [sys.executable, os.path.join(SKILL_ROOT, "scripts", "checkpoint.py"),
             "--state-dir", self.state, "create", "--files", self.f1, "--label", "cli"],
            capture_output=True, text=True, env=env)
        self.assertEqual(create.returncode, 0)
        cp_id = json.loads(create.stdout)["created"]
        with open(self.f1, "w") as fh:
            fh.write("changed")
        rb = subprocess.run(
            [sys.executable, os.path.join(SKILL_ROOT, "scripts", "checkpoint.py"),
             "--state-dir", self.state, "rollback", "--checkpoint", cp_id],
            capture_output=True, text=True)
        self.assertEqual(rb.returncode, 0)
        with open(self.f1) as fh:
            self.assertEqual(fh.read(), '{"a": 1}')


class TestTraversalRejected(unittest.TestCase):
    """Regression: checkpoint id / manifest traversal (audit 2026-12-19)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.root = os.path.join(self.tmp, "proj")
        self.state = os.path.join(self.tmp, "state")
        os.makedirs(self.root)
        self.f1 = os.path.join(self.root, "a.txt")
        with open(self.f1, "w") as fh:
            fh.write("original")

    def test_traversal_id_rejected(self):
        for bad in ("../evil", "..", "a/b", "/etc/passwd", "", ".hidden"):
            with self.assertRaises(ValueError):
                ckpt.rollback(self.state, bad)
            with self.assertRaises(ValueError):
                ckpt.verify_checkpoint(self.state, bad)

    def _tamper(self, mutate):
        cp_id = ckpt.create_checkpoint(self.state, [self.f1])
        mpath = os.path.join(self.state, "checkpoints", cp_id, "checkpoint.json")
        with open(mpath) as fh:
            manifest = json.load(fh)
        mutate(manifest)
        with open(mpath, "w") as fh:
            json.dump(manifest, fh)
        return cp_id

    def test_manifest_rel_escape_rejected(self):
        cp_id = self._tamper(lambda m: m["files"][0].update(rel="../../evil.txt"))
        with self.assertRaises(ValueError):
            ckpt.rollback(self.state, cp_id)

    def test_manifest_target_outside_root_rejected(self):
        outside = os.path.join(self.tmp, "outside.txt")
        cp_id = self._tamper(lambda m: m["files"][0].update(path=outside))
        with self.assertRaises(ValueError):
            ckpt.rollback(self.state, cp_id)
        self.assertFalse(os.path.exists(outside))

    def test_manifest_id_mismatch_rejected(self):
        cp_id = self._tamper(lambda m: m.update(id="other-id"))
        with self.assertRaises(ValueError):
            ckpt.rollback(self.state, cp_id)


if __name__ == "__main__":
    unittest.main()
