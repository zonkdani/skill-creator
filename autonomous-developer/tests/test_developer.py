#!/usr/bin/env python3
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile

SCRIPT = Path(__file__).resolve().parents[1]/"scripts"/"develop.py"


class Project(unittest.TestCase):
    def setUp(self):
        box=tempfile.TemporaryDirectory()
        self.addCleanup(box.cleanup)
        self.root=Path(box.name)
        self.ws=self.root/"job"
        self.src=self.root/"input"
        self.src.mkdir()
        (self.src/"calc.py").write_text("def add(a,b): return a-b\n")
        (self.src/"tests").mkdir()
        (self.src/"tests/test_calc.py").write_text(
            "import unittest, os\nfrom calc import add\n"
            "class Sum(unittest.TestCase):\n"
            "    def test_value(self): self.assertEqual(add(1,2),3)\n"
            "    def test_private(self): self.assertNotIn('MUSE_TEST_MARKER',os.environ)\n")
        self.out=self.root/"verified.zip"

    def cli(self,mode,*opts,code=0):
        r=subprocess.run([sys.executable,"-I","-B",str(SCRIPT),mode,str(self.ws),*map(str,opts)],
                         capture_output=True,timeout=25,env=dict(os.environ,MUSE_TEST_MARKER="test"))
        self.assertEqual(r.returncode,code,r.stdout+r.stderr)
        return json.loads(r.stdout)

    def begin(self,code=0):
        return self.cli("start","--source",self.src,"--goal","Uji penjumlahan","--accept","1+2=3",code=code)

    def fix(self):
        (self.ws/"work/calc.py").write_text("def add(a,b): return a+b\n")

    def test_end_to_end(self):
        self.begin()
        bad=self.cli("check","--run-tests",code=1)
        self.assertTrue(bad["tests"]["failed"])
        self.cli("export","--out",self.out,code=2)
        self.fix()
        report=self.cli("check","--run-tests")
        self.assertEqual(report["tests"]["total"],2)
        self.assertIn("calc.py",report["changes"]["modified"])
        self.assertIn("+def add",(self.ws/"changes.diff").read_text())
        self.assertEqual(self.cli("export","--out",self.out)["test_status"],"passed")
        with zipfile.ZipFile(self.out) as z:
            self.assertEqual(sorted(z.namelist()),["calc.py","tests/test_calc.py"])
        self.assertIn("a-b",(self.src/"calc.py").read_text())
        self.cli("export","--out",self.out,code=2)

    def test_workspace_already_exists(self):
        self.begin()
        self.fix()
        self.begin(2)
        self.assertIn("a+b",(self.ws/"work/calc.py").read_text())

    def test_stale_proof(self):
        self.begin()
        self.fix()
        self.cli("check","--run-tests")
        (self.ws/"work/data.json").write_text("[]")
        self.assertFalse(self.cli("status")["current"])
        self.cli("export","--out",self.out,code=2)
        self.assertFalse(self.out.exists())

    def test_invalid_syntax(self):
        self.begin()
        (self.ws/"work/calc.py").write_text("def broken(")
        (self.ws/"work/config.json").write_text("{ bad }")
        self.assertEqual(len(self.cli("check",code=1)["syntax"]),2)

    def test_no_tests_and_skipped(self):
        self.cli("start","--goal","Kosong","--accept","Tes dibuat")
        (self.ws/"work/task.py").write_text("pass")
        self.cli("check","--run-tests",code=1)
        (self.ws/"work/tests").mkdir()
        (self.ws/"work/tests/test_skip.py").write_text(
            "import unittest\nclass T(unittest.TestCase):\n"
            "    @unittest.skip('blocked')\n    def test_s(self): pass\n")
        self.cli("check","--run-tests",code=1)

    def test_static_draft(self):
        self.begin()
        self.assertEqual(self.cli("check")["status"],"static-only")
        self.cli("export","--out",self.out,code=2)
        a=self.cli("export","--draft","--out",self.root/"code-draft.zip")
        self.assertTrue(a["draft"])

    def test_secrets(self):
        (self.src/".env").write_text("test")
        self.begin(2)
        (self.src/".env").unlink()
        (self.src/"data.txt").write_text("Bearer "+"z"*20)
        r=self.begin(2)
        self.assertNotIn("z"*20,str(r))

    def test_baseline_guard(self):
        self.begin()
        (self.ws/"original/calc.py").write_text("pass")
        self.cli("check",code=2)

    def test_timeout(self):
        self.begin()
        (self.ws/"work/tests/test_calc.py").write_text("import time\ntime.sleep(5)")
        ans=self.cli("check","--run-tests","--timeout","1",code=1)
        self.assertIn("waktu",ans["tests"]["reason"])

    @unittest.skipUnless(os.name=="posix","needs symlinks")
    def test_symlink(self):
        (self.src/"escape").symlink_to(self.root)
        self.begin(2)


if __name__=="__main__":
    unittest.main()
