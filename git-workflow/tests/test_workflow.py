import contextlib
import shutil
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import workflow
from run import integrity_ok, passed


class Offline(unittest.TestCase):
    def git(self, *args, check=True):
        return subprocess.run(["git", *args], check=check, capture_output=True)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(temp.name)
        env = patch.dict(os.environ, dict(PATH=os.environ["PATH"], HOME=temp.name,
                         GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file",
                         GIT_TERMINAL_PROMPT="0"), clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.git("init", "-b", "main")
        self.git("config", "user.name", "Offline")
        self.git("config", "user.email", "test@example.invalid")
        self.commit("initial")
        self.git("switch", "-c", "feat/example")

    def commit(self, message):
        Path("sample").write_text(message)
        self.git("add", "--", "sample")
        self.git("commit", "-m", message)
        return self.git("rev-parse", "HEAD").stdout[:12].decode()

    def test_status(self):
        self.assertEqual(workflow.report(["status"]), "clean, unmerged paths: 0")
        Path("KEY=private").touch()
        self.assertEqual(workflow.report(["status"]), "dirty, unmerged paths: 0")

    def test_conflict(self):
        self.commit("one")
        self.git("switch", "main")
        self.commit("two")
        self.assertEqual(self.git("merge", "feat/example", check=False).returncode, 1)
        self.assertEqual(workflow.report(["status"]), "dirty, unmerged paths: 1")

    def test_range_and_secret_suppression(self):
        self.assertEqual(workflow.changelog("main"), "No commits")
        a = self.commit("fix(api)!: KEY=private")
        b = self.commit('fix: {"password":"private"}')
        c = self.commit("ghp_" + "X" * 36)
        self.assertEqual(workflow.changelog("main"), f"- other: {c}\n- fix: {b}, {a}")

    def test_reject_commands_and_options(self):
        with patch.object(workflow, "run") as run:
            for args in (["push", "--force"], ["reset", "--hard"], ["branch", "-D"],
                         ["rebase"], ["pr", "--help"], ["changelog", "--all"],
                         ["changelog", "main..HEAD"]):
                with self.assertRaises(ValueError):
                    workflow.report(args)
            run.assert_not_called()

    def test_pr(self):
        for state in ("UNKNOWN", "MERGEABLE", "CONFLICTING"):
            raw = '{"state":"OPEN","isDraft":true,"mergeable":"%s","extra":"KEY=value"}' % state
            with patch.object(workflow, "run", return_value=raw) as run:
                self.assertEqual(workflow.report(["pr", "7"]), f"OPEN draft=True mergeable={state}")
                run.assert_called_once_with("gh", "pr", "view", "7", "--json", "state,isDraft,mergeable")

    def test_failure_is_private(self):
        for response in (b'{"state":"private","isDraft":true,"mergeable":"UNKNOWN"}',
                         b"invalid private", subprocess.CalledProcessError(1, "gh", stderr=b"private")):
            output = io.StringIO()
            with patch.object(workflow, "run", side_effect=[response]), \
                    contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
                self.assertEqual(workflow.main(["pr", "7"]), 1)
            self.assertNotIn("private", output.getvalue())

    def test_runner_guard(self):
        result = unittest.TestResult()
        self.assertFalse(passed(result))
        unittest.FunctionTestCase(lambda: self.skipTest("offline")).run(result)
        self.assertEqual(len(result.skipped), 1)
        self.assertFalse(passed(result))
        unittest.FunctionTestCase(lambda: None).run(result)
        self.assertTrue(passed(result))
    def test_runner_integrity(self):
        self.assertTrue(integrity_ok())
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            shutil.copytree(Path(__file__).resolve().parent, root / "tests")
            shutil.copytree(Path(__file__).resolve().parents[1] / "scripts",
                            root / "scripts")
            self.assertTrue(integrity_ok(root / "tests"))
            target = root / "tests" / "test_workflow.py"
            weakened = target.read_text().replace(
                'self.assertEqual(workflow.report(["status"]), "clean, unmerged paths: 0")',
                "pass", 1)
            self.assertNotEqual(weakened, target.read_text())
            target.write_text(weakened)
            self.assertFalse(integrity_ok(root / "tests"))
            target.unlink()
            self.assertFalse(integrity_ok(root / "tests"))
