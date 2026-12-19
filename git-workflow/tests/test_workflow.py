import json
import shutil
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

    def fixture(self):
        home = Path.cwd() / ".git"
        origin = home / "origin.git"
        self.git("init", "--bare", str(origin))
        url = "https://github.com/offline/example.git"
        # Local url.insteadOf may be stripped by hardened Git wrappers;
        # a temporary global config carries the same offline rewrite.
        config = home / "globalconfig"
        config.write_text(f'[url "{origin}"]\n\tinsteadOf = {url}\n')
        os.environ["GIT_CONFIG_GLOBAL"] = str(config)
        self.git("remote", "add", "origin", url)
        self.git("push", "origin", "main")
        self.log = home / "calls"
        self.fake = home / "gh"
        self.fake.write_text(f"#!{sys.executable}\n" + """
import json, os, sys
with open(".git/calls", "a") as log:
    print(json.dumps(sys.argv[1:]), file=log)
print("password=hidden", file=sys.stderr)
if os.getenv("FAIL"):
    sys.exit(1)
print(os.getenv("RESPONSE", "KEY=hidden"))
""")
        self.fake.chmod(0o755)
        os.environ["PATH"] = str(home) + os.pathsep + os.environ["PATH"]

    def cli(self, *args, ok=True):
        p = subprocess.run([sys.executable, "-B", workflow.__file__, *args],
                           capture_output=True, text=True)
        output = p.stdout + p.stderr
        self.assertNotIn("hidden", output)
        self.assertNotIn("Traceback", output)
        self.assertEqual(p.returncode, 0 if ok else 1, output)
        return output.strip()

    branch = ("branch", "fix/new-branch", "--base", "main")
    draft = ("draft", "--base", "main", "--title", "Fix docs", "--tujuan", "A",
             "--perubahan", "B", "--risiko", "C", "--verifikasi", "D")
    save = ("commit", "--message", "docs(api): update sample", "sample")

    def snapshot(self):
        return [self.git(*cmd).stdout for cmd in (
            ("status", "--porcelain=v1", "-b"), ("show-ref",), ("ls-files", "-s"),
            ("ls-remote", "origin"), ("diff",), ("diff", "--cached"))]

    def test_dry_run(self):
        self.fixture()
        Path("sample").write_text("change")
        before = self.snapshot()
        for args in (self.branch, self.save, ("push",), self.draft):
            self.assertIn("Dry-run", self.cli(*args))
            self.assertEqual(before, self.snapshot())
            self.cli(*args, "--approve-wrong", ok=False)
        self.assertFalse(self.log.exists())

    def test_branch(self):
        self.fixture()
        self.commit("ahead")
        self.cli(*self.branch, "--approve-branch")
        self.assertEqual(self.git("branch", "--show-current").stdout, b"fix/new-branch\n")
        self.assertEqual(self.git("rev-parse", "HEAD").stdout, self.git("rev-parse", "main").stdout)
        self.cli(*self.branch, "--approve-branch", "--allow-dirty", ok=False)

    def test_dirty_and_stale(self):
        self.fixture()
        self.git("switch", "main")
        Path("new").touch()
        self.assertIn("Dirty", self.cli(*self.branch, "--approve-branch", ok=False))
        self.cli(*self.branch, "--approve-branch", "--allow-dirty")
        self.assertTrue(Path("new").exists())
        self.git("switch", "main")
        self.commit("ahead")
        self.assertIn("stale", self.cli("branch", "fix/next", "--base", "main",
                                       "--allow-dirty", "--approve-branch", ok=False))

    def test_atomic(self):
        Path("sample").write_text("change")
        Path("extra").write_text("other")
        self.git("add", "extra")
        Path("new").write_text("new")
        self.cli(*self.save, "new", "--approve-commit")
        self.assertEqual(self.git("diff", "--name-only", "HEAD^", "HEAD").stdout, b"new\nsample\n")
        self.assertEqual(self.git("diff", "--cached", "--name-only").stdout, b"extra\n")
        self.assertEqual(self.git("log", "-1", "--format=%s").stdout, b"docs(api): update sample\n")

    def test_partial_staging(self):
        Path("sample").write_text("staged")
        self.git("add", "sample")
        Path("sample").write_text("later")
        self.assertIn("Partially", self.cli(*self.save, "--approve-commit", ok=False))
        self.assertEqual(self.git("show", ":sample").stdout, b"staged")

    def test_partial_staging_multi_file(self):
        # Regression: NUL-separated diff lists must be split on real NUL,
        # or a partially staged file hides behind a second staged file.
        Path("extra").write_text("extra")
        self.git("add", "extra")
        self.git("commit", "-m", "add extra")
        Path("sample").write_text("staged")
        self.git("add", "sample")
        Path("sample").write_text("later")
        Path("extra").write_text("extra-staged")
        self.git("add", "extra")
        before = self.git("rev-parse", "HEAD").stdout
        self.assertIn("Partially", self.cli(
            "commit", "--approve-commit", "--message", "fix: multi",
            "sample", "extra", ok=False))
        self.assertEqual(self.git("rev-parse", "HEAD").stdout, before)
        self.assertEqual(self.git("show", ":sample").stdout, b"staged")

    def test_env_cannot_redirect_repo(self):
        # Regression: GIT_DIR/GIT_WORK_TREE must not move an approved
        # commit into a different repository.
        other = Path("other-repo")
        other.mkdir()
        self.git("-C", "other-repo", "init", "-b", "main")
        self.git("-C", "other-repo", "config", "user.name", "Offline")
        self.git("-C", "other-repo", "config", "user.email", "test@example.invalid")
        (other / "sample").write_text("other")
        self.git("-C", "other-repo", "add", "sample")
        self.git("-C", "other-repo", "commit", "-m", "other init")
        (other / "sample").write_text("other change")
        os.environ["GIT_DIR"] = str((other / ".git").resolve())
        os.environ["GIT_WORK_TREE"] = str(other.resolve())
        Path("sample").write_text("change")
        self.cli(*self.save, "--approve-commit")
        del os.environ["GIT_DIR"], os.environ["GIT_WORK_TREE"]
        self.assertEqual(self.git("log", "-1", "--format=%s").stdout,
                         b"docs(api): update sample\n")
        self.assertEqual(
            self.git("-C", "other-repo", "log", "-1", "--format=%s").stdout,
            b"other init\n")

    def test_tag(self):
        self.git("tag", "v1.0")
        sha = self.commit("feat: Bearer hidden")
        self.assertEqual(self.cli("changelog", "v1.0"), "- feat: " + sha)

    def test_secrets(self):
        before = self.git("rev-parse", "HEAD").stdout
        for category, value in (("assignment", "KEY=hidden"), ("assignment", "password=hidden"),
                                ("assignment", "MISTRAL_API_KEY=hidden"),
                                ("assignment", "password: hidden"),
                                ("assignment", "client_secret: hidden"),
                                ("assignment", "api_key: hidden"),
                                ("json", '{"api_key":"hidden"}'), ("token", "sk-hidden"),
                                ("bearer", "Bearer hidden"),
                                ("private-key", "-----BEGIN RSA " + "PRIVATE KEY-----\nhidden")):
            Path("sample").write_text(value)
            self.assertIn(category, self.cli(*self.save, "--approve-commit", ok=False))
            self.assertEqual(before, self.git("rev-parse", "HEAD").stdout)
            self.assertFalse(self.git("diff", "--cached").stdout)

    def test_paths_and_injection(self):
        Path("link").symlink_to(Path.cwd().parent)
        for value in ("../outside", "/etc/hosts", "-a", ":(glob)*", ".", "link/file", ".git/config"):
            self.cli("commit", "--approve-commit", "--message", "fix: test", "--", value, ok=False)
        for name in ("--force", "feat/Bad", "fix/../x", "fix/foo:main", "main"):
            self.cli("branch", name, "--base", "main", "--approve-branch", ok=False)
        for args in (("push", "--approve-push", "--force"), (*self.save, "--approve-comm"),
                     (*self.save, "--approve-commit", "--amend"), ("clean",), ("rebase",),
                     ("commit", "--approve-commit", "--message", "bad", "sample")):
            self.cli(*args, ok=False)

    def test_push_and_draft(self):
        self.fixture()
        self.commit("feat: change")
        self.cli(*self.draft, "--approve-draft", ok=False)
        self.cli("push", "--approve-push")
        self.assertEqual(self.git("ls-remote", "origin", "refs/heads/feat/example").stdout.split()[0],
                         self.git("rev-parse", "HEAD").stdout.strip())
        self.cli(*self.draft, "--approve-draft")
        calls = [json.loads(line) for line in self.log.read_text().splitlines()]
        self.assertEqual(calls, [["auth", "status"]] * 3 + [
            ["pr", "create", "--repo", "offline/example", "--draft", "--base", "main", "--head", "feat/example",
             "--title", "Fix docs", "--body", "## Tujuan\nA\n\n## Perubahan\nB\n\n## Risiko\nC\n\n## Verifikasi\nD"]])

    def test_pr(self):
        self.fixture()
        for state in ("UNKNOWN", "MERGEABLE", "CONFLICTING"):
            os.environ["RESPONSE"] = json.dumps(dict(state="OPEN", isDraft=True, mergeable=state,
                reviewDecision="CHANGES_REQUESTED", statusCheckRollup=[
                    dict(conclusion="FAILURE", name="hidden"), dict(state="SUCCESS"),
                    dict(status="QUEUED"), dict(state="hidden")]))
            self.assertEqual(self.cli("pr", "7"), f"OPEN draft=True mergeable={state} "
                             "review=CHANGES_REQUESTED checks ok=1 failed=1 pending=1 other=1")
        self.assertEqual(json.loads(self.log.read_text().splitlines()[-1]),
                         ["pr", "view", "7", "--repo", "offline/example", "--json", workflow.FIELDS])
        for raw in ("invalid hidden", '{"state":"hidden"}'):
            os.environ["RESPONSE"] = raw
            self.cli("pr", "7", ok=False)

    def test_login_required(self):
        self.fixture()
        os.environ["FAIL"] = "1"
        before = self.snapshot()
        for args in (("push", "--approve-push"), (*self.draft, "--approve-draft"), ("pr", "7")):
            self.assertIn("authentication", self.cli(*args, ok=False))
        self.assertEqual(before, self.snapshot())
        self.assertEqual(self.log.read_text().splitlines(), ['["auth", "status"]'] * 3)
        (self.fake.parent / "git").symlink_to(shutil.which("git"))
        os.environ["PATH"] = str(self.fake.parent)
        self.fake.rename(self.fake.with_suffix(".disabled"))
        self.assertIn("unavailable", self.cli("push", "--approve-push", ok=False))


class SecretScanRegression(unittest.TestCase):
    """Audit 2026-12-19: SESSION/COOKIE/AUTH/secret_value/JWT must be caught."""

    def test_new_secret_names_detected(self):
        for text in ("SESSION_ID=abc123", "COOKIE: abc123", "AUTH=abc123",
                     "secret_value=abc123", "auth_token: abc123",
                     '"session_id": "abc123"', "'cookie': 'abc123'"):
            with self.assertRaises(Exception, msg=text):
                workflow.scan(text)

    def test_jwt_detected(self):
        jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.signaturepart123"
        with self.assertRaises(Exception):
            workflow.scan("value " + jwt)

    def test_innocent_names_not_flagged(self):
        for text in ("MONKEY=banana", "AUTHOR=someone", "keyboard=us"):
            workflow.scan(text)  # must not raise
