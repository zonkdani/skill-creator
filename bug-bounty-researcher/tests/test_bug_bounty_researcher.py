#!/usr/bin/env python3
"""Unit tests for the bug-bounty-researcher skill.

All tests run locally: the intentionally vulnerable fixture binds to
127.0.0.1 only and is only touched through scope files that allow private
addresses. Also validates the skill with the repo's skill-creator validator
and security auditor.
"""

import datetime
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(SKILL_DIR, "scripts")
REPO_ROOT = os.path.dirname(SKILL_DIR)
CREATOR = os.path.join(REPO_ROOT, "skill-creator")
FIXTURE = os.path.join(SKILL_DIR, "assets", "fixtures", "vulnerable_app.py")


def load_module(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(SCRIPTS, filename))
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, SCRIPTS)
    spec.loader.exec_module(module)
    return module


scope_guard = load_module("scope_guard", "scope_guard.py")
cvss_calc = load_module("cvss_calc", "cvss_calc.py")
dedup = load_module("dedup", "dedup.py")
rate_limit = load_module("rate_limit", "rate_limit.py")
evidence = load_module("evidence", "evidence.py")
report_gen = load_module("report_gen", "report_gen.py")
progress = load_module("progress", "progress.py")
audit_target = load_module("audit_target", "audit_target.py")


def run_cli(script, *args):
    return subprocess.run(
        [sys.executable, os.path.join(SCRIPTS, script), *args],
        capture_output=True, text=True, timeout=60,
    )


def future_date(days=30):
    return (datetime.date.today() + datetime.timedelta(days=days)).isoformat()


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh)
    return path


class ScopeGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.scope = {
            "program": "t", "authorized": True,
            "authorization_ref": "TEST-REF-0001", "expires": future_date(),
            "active_testing_authorized": True,
            "in_scope": [{"type": "domain", "value": "example.com"}],
            "out_of_scope": [{"type": "domain", "value": "blog.example.com"}],
        }

    def tearDown(self):
        self.tmp.cleanup()

    def test_in_scope_and_subdomain_allowed(self):
        ok, _ = scope_guard.decide(self.scope, "example.com")
        self.assertTrue(ok)
        ok, _ = scope_guard.decide(self.scope, "api.example.com")
        self.assertTrue(ok)

    def test_out_of_scope_and_lookalike_denied(self):
        for target in ("blog.example.com", "example.com.evil.net", "notexample.com", "evil-example.com"):
            ok, reason = scope_guard.decide(self.scope, target)
            self.assertFalse(ok, target)
            self.assertIn("scope", reason)

    def test_private_address_denied_without_allow_private(self):
        scope = dict(self.scope, in_scope=[{"type": "ip", "value": "127.0.0.1"}])
        ok, reason = scope_guard.decide(scope, "127.0.0.1")
        self.assertFalse(ok)
        scope["in_scope"][0]["allow_private"] = True
        ok, _ = scope_guard.decide(scope, "127.0.0.1")
        self.assertTrue(ok)

    def test_authorization_required(self):
        no_auth = dict(self.scope, authorized=False)
        ok, reason = scope_guard.decide(no_auth, "example.com")
        self.assertFalse(ok)
        expired = dict(self.scope, expires="2020-01-01")
        ok, reason = scope_guard.decide(expired, "example.com")
        self.assertFalse(ok)
        no_ref = dict(self.scope, authorization_ref="")
        ok, _ = scope_guard.decide(no_ref, "example.com")
        self.assertFalse(ok)

    def test_active_requires_flag_and_scope_opt_in(self):
        ok, _ = scope_guard.decide(self.scope, "example.com", active=True, confirm=False)
        self.assertFalse(ok)
        ok, _ = scope_guard.decide(self.scope, "example.com", active=True, confirm=True)
        self.assertTrue(ok)
        passive_only = dict(self.scope, active_testing_authorized=False)
        ok, reason = scope_guard.decide(passive_only, "example.com", active=True, confirm=True)
        self.assertFalse(ok)

    def test_cli_exit_codes(self):
        path = write_json(os.path.join(self.tmp.name, "scope.json"), self.scope)
        r = run_cli("scope_guard.py", "check", "--scope", path, "--target", "example.com")
        self.assertEqual(r.returncode, 0)
        r = run_cli("scope_guard.py", "check", "--scope", path, "--target", "evil.net")
        self.assertEqual(r.returncode, 1)
        r = run_cli("scope_guard.py", "check-active", "--scope", path, "--target", "example.com")
        self.assertEqual(r.returncode, 1)
        r = run_cli("scope_guard.py", "check-active", "--scope", path, "--target", "example.com",
                    "--confirm-authorization")
        self.assertEqual(r.returncode, 0)


class CvssTests(unittest.TestCase):
    VECTORS = [
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H", 9.8),
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N", 7.5),
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:R/S:C/C:L/I:L/A:N", 6.1),
        ("CVSS:3.1/AV:N/AC:H/PR:N/UI:N/S:U/C:H/I:N/A:N", 5.9),
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:C/C:H/I:H/A:H", 10.0),
        ("CVSS:3.1/AV:P/AC:H/PR:H/UI:R/S:U/C:N/I:N/A:N", 0.0),
    ]

    def test_known_vectors(self):
        for vector, expected in self.VECTORS:
            self.assertAlmostEqual(cvss_calc.base_score(vector), expected, places=1, msg=vector)

    def test_severity_ratings(self):
        self.assertEqual(cvss_calc.severity(0.0), "None")
        self.assertEqual(cvss_calc.severity(3.9), "Low")
        self.assertEqual(cvss_calc.severity(4.0), "Medium")
        self.assertEqual(cvss_calc.severity(6.9), "Medium")
        self.assertEqual(cvss_calc.severity(7.0), "High")
        self.assertEqual(cvss_calc.severity(8.9), "High")
        self.assertEqual(cvss_calc.severity(9.0), "Critical")

    def test_invalid_vector_rejected(self):
        with self.assertRaises(ValueError):
            cvss_calc.base_score("CVSS:2.0/AV:N")


class DedupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store_path = os.path.join(self.tmp.name, "store.json")
        self.finding = {
            "title": "Reflected XSS in search", "target": "https://app.example.com",
            "endpoint": "/search", "parameter": "q", "vulnerability_class": "XSS",
            "validation_status": "validated",
        }

    def tearDown(self):
        self.tmp.cleanup()

    def test_fingerprint_stable_and_sensitive(self):
        f1 = dedup.fingerprint(self.finding)
        f2 = dedup.fingerprint(dict(self.finding, title="different title"))
        f3 = dedup.fingerprint(dict(self.finding, parameter="id"))
        self.assertEqual(f1, f2)
        self.assertNotEqual(f1, f3)

    def test_duplicate_detection_and_fp_filtering(self):
        store, added, _ = dedup.add_finding(dedup.load_store(self.store_path), self.finding)
        self.assertTrue(added)
        store, added, _ = dedup.add_finding(store, dict(self.finding))
        self.assertFalse(added)
        fp = dict(self.finding, parameter="id", validation_status="false_positive")
        store, added, _ = dedup.add_finding(store, fp)
        self.assertTrue(added)
        active = dedup.active_findings(store)
        self.assertEqual(len(active), 1)
        self.assertEqual(active[0]["parameter"], "q")

    def test_cli_add_and_filter(self):
        fpath = write_json(os.path.join(self.tmp.name, "f.json"), self.finding)
        r = run_cli("dedup.py", "add", "--store", self.store_path, "--finding", fpath)
        self.assertEqual(r.returncode, 0)
        r = run_cli("dedup.py", "add", "--store", self.store_path, "--finding", fpath)
        self.assertEqual(r.returncode, 3)
        r = run_cli("dedup.py", "filter-fp", "--store", self.store_path)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(len(json.loads(r.stdout)["findings"]), 1)


class RateLimitTests(unittest.TestCase):
    def test_token_bucket(self):
        state = {"buckets": {}}
        now = 1000.0
        for _ in range(3):
            allowed, _ = rate_limit.consume(state, "example.com", 3, 0.5, now=now)
            self.assertTrue(allowed)
        allowed, remaining = rate_limit.consume(state, "example.com", 3, 0.5, now=now)
        self.assertFalse(allowed)
        allowed, _ = rate_limit.consume(state, "example.com", 3, 0.5, now=now + 4.0)
        self.assertTrue(allowed)

    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = os.path.join(tmp, "rl.json")
            for _ in range(2):
                r = run_cli("rate_limit.py", "consume", "--state", state, "--target", "t.example.com",
                            "--capacity", "2", "--per-second", "0.1")
                self.assertEqual(r.returncode, 0)
            r = run_cli("rate_limit.py", "consume", "--state", state, "--target", "t.example.com",
                        "--capacity", "2", "--per-second", "0.1")
            self.assertEqual(r.returncode, 1)


class FixtureServerMixin:
    @classmethod
    def start_fixture(cls):
        spec = importlib.util.spec_from_file_location("vulnerable_app", FIXTURE)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        cls.server = module.make_server(0)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.port}"

    @classmethod
    def stop_fixture(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def local_scope(self, tmp, active=True):
        scope = {
            "program": "local-fixture", "authorized": True,
            "authorization_ref": "LOCAL-FIXTURE-AUTH-0001", "expires": future_date(),
            "active_testing_authorized": active,
            "in_scope": [{"type": "ip", "value": "127.0.0.1", "allow_private": True}],
            "out_of_scope": [],
        }
        return write_json(os.path.join(tmp, "scope.json"), scope)


class EndToEndTests(FixtureServerMixin, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.start_fixture()

    @classmethod
    def tearDownClass(cls):
        cls.stop_fixture()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.scope_path = self.local_scope(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_passive_headers_and_active_probe(self):
        r = run_cli("audit_target.py", "headers", "--target", self.base + "/", "--scope", self.scope_path)
        self.assertEqual(r.returncode, 0, r.stderr)
        report = json.loads(r.stdout)
        self.assertIn("content-security-policy", report["missing_security_headers"])

        r = run_cli("audit_target.py", "probe-reflected", "--target", self.base + "/search",
                    "--param", "q", "--scope", self.scope_path)
        self.assertEqual(r.returncode, 1)
        r = run_cli("audit_target.py", "probe-reflected", "--target", self.base + "/search",
                    "--param", "q", "--scope", self.scope_path, "--confirm-authorization")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(json.loads(r.stdout)["reflected"])

    def test_full_pipeline_produces_report(self):
        transcript_path = os.path.join(self.tmp.name, "transcript.txt")
        with open(transcript_path, "w", encoding="utf-8") as fh:
            fh.write(f"GET /search?q=bbprobe7f3a9c HTTP/1.1\nHost: 127.0.0.1:{self.port}\n\n")
        with urllib.request.urlopen(f"{self.base}/search?q=bbprobe7f3a9c", timeout=10) as resp:
            body = resp.read()
        import hashlib
        meta_path = write_json(os.path.join(self.tmp.name, "meta.json"), {
            "request": {"method": "GET", "url": f"{self.base}/search?q=bbprobe7f3a9c", "headers": {}},
            "response_sha256": hashlib.sha256(body).hexdigest(),
        })
        ev_dir = os.path.join(self.tmp.name, "evidence")
        r = run_cli("evidence.py", "collect", "--evidence-dir", ev_dir, "--name", "xss-demo",
                    "--transcript", transcript_path, "--meta", meta_path)
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run_cli("evidence.py", "verify", "--evidence-dir", ev_dir, "--name", "xss-demo")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run_cli("evidence.py", "reproduce", "--evidence-dir", ev_dir, "--name", "xss-demo",
                    "--scope", self.scope_path, "--confirm-authorization")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run_cli("evidence.py", "reproduce", "--evidence-dir", ev_dir, "--name", "xss-demo",
                    "--scope", self.scope_path)
        self.assertEqual(r.returncode, 1)

        digest = hashlib.sha256(body).hexdigest()
        finding = {
            "title": "Reflected XSS in /search parameter q",
            "target": self.base, "endpoint": "/search", "parameter": "q",
            "vulnerability_class": "Cross-Site Scripting (XSS)",
            "cvss_vector": "CVSS:3.1/AV:N/AC:L/PR:N/UI:R/S:C/C:L/I:L/A:N",
            "severity": "Medium", "description": "The q parameter is reflected unescaped.",
            "impact": "Script execution in victims' browsers on the origin.",
            "steps_to_reproduce": f"GET {self.base}/search?q=<marker> reflects the marker unescaped.",
            "remediation": "HTML-encode all reflected output.",
            "evidence_sha256": digest, "validation_status": "validated",
            "researcher": "skill-test", "program": "local-fixture",
            "authorization_ref": "LOCAL-FIXTURE-AUTH-0001",
        }
        finding_path = write_json(os.path.join(self.tmp.name, "finding.json"), finding)
        store_path = os.path.join(self.tmp.name, "store.json")
        r = run_cli("dedup.py", "add", "--store", store_path, "--finding", finding_path)
        self.assertEqual(r.returncode, 0)
        r = run_cli("dedup.py", "add", "--store", store_path, "--finding", finding_path)
        self.assertEqual(r.returncode, 3)
        r = run_cli("cvss_calc.py", "score", "--vector", finding["cvss_vector"], "--json")
        self.assertEqual(json.loads(r.stdout)["base_score"], 6.1)
        for platform in ("hackerone", "bugcrowd", "immunefi"):
            out = os.path.join(self.tmp.name, f"{platform}.md")
            r = run_cli("report_gen.py", "generate", "--platform", platform, "--finding", finding_path,
                        "--template-dir", os.path.join(SKILL_DIR, "assets", "templates"), "-o", out)
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(out, encoding="utf-8") as fh:
                text = fh.read()
            self.assertIn("Reflected XSS", text)
            self.assertIn(digest, text)

    def test_report_gen_refuses_unverified(self):
        finding = {
            "title": "Unverified", "target": self.base, "vulnerability_class": "XSS",
            "cvss_vector": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H",
            "severity": "Critical", "description": "d", "impact": "i",
            "steps_to_reproduce": "s", "evidence_sha256": "", "validation_status": "unverified",
            "researcher": "t", "program": "local-fixture",
        }
        fpath = write_json(os.path.join(self.tmp.name, "f.json"), finding)
        r = run_cli("report_gen.py", "generate", "--platform", "hackerone", "--finding", fpath,
                    "--template-dir", os.path.join(SKILL_DIR, "assets", "templates"))
        self.assertEqual(r.returncode, 4)

    def test_progress_log(self):
        state = os.path.join(self.tmp.name, "state.json")
        r = run_cli("progress.py", "init", "--state", state, "--program", "local-fixture")
        self.assertEqual(r.returncode, 0)
        r = run_cli("progress.py", "record-step", "--state", state, "--text", "recon done")
        self.assertEqual(r.returncode, 0)
        r = run_cli("progress.py", "record-note", "--state", state, "--text", "fixture reflects input")
        self.assertEqual(r.returncode, 0)
        finding = {"title": "XSS", "target": self.base, "endpoint": "/search", "parameter": "q",
                   "vulnerability_class": "XSS", "validation_status": "validated"}
        fpath = write_json(os.path.join(self.tmp.name, "f.json"), finding)
        r = run_cli("progress.py", "link-finding", "--state", state, "--finding", fpath)
        self.assertEqual(r.returncode, 0)
        r = run_cli("progress.py", "link-finding", "--state", state, "--finding", fpath)
        self.assertEqual(r.returncode, 3)
        r = run_cli("progress.py", "summary", "--state", state)
        self.assertEqual(r.returncode, 0)
        self.assertIn("findings: 1", r.stdout)


class SourceAuditTests(unittest.TestCase):
    def test_scan_source_finds_dependency_and_pattern(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "requirements.txt"), "w", encoding="utf-8") as fh:
                fh.write("requests==2.31.0\nflask==3.0.0\n")
            src = os.path.join(tmp, "app.py")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write("import pickle\n")
                fh.write("query = \"SELECT * FROM users WHERE id = \" + user_id\n")
            r = run_cli("audit_target.py", "scan-source", "--path", tmp)
            self.assertEqual(r.returncode, 0, r.stderr)
            report = json.loads(r.stdout)
            self.assertEqual(report["summary"]["dependency"], 1)
            self.assertTrue(any(f["pattern"] == "sql-concatenation" for f in report["source_findings"]))


class SkillConformanceTests(unittest.TestCase):
    def test_repo_validator_passes(self):
        r = subprocess.run([sys.executable, os.path.join(CREATOR, "scripts", "validate_skill.py"), SKILL_DIR],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_repo_security_auditor_clean(self):
        r = subprocess.run([sys.executable, os.path.join(CREATOR, "scripts", "audit_skill.py"), SKILL_DIR, "--json"],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        report = json.loads(r.stdout)
        self.assertEqual(report["summary"]["total"], 0, json.dumps(report["findings"], indent=2))


if __name__ == "__main__":
    unittest.main(verbosity=2)
