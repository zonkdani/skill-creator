#!/usr/bin/env python3
from pathlib import Path
import io
import json
import os
import stat
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import manager as m


def make(version="v1",extra=(),name="demo",folder="demo",body=None):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w") as z:
        z.writestr(folder+"/SKILL.md",body or "---\nname: "+name+"\ndescription: Skill uji\n---\nUji\n")
        z.writestr(folder+"/scripts/demo.py","# "+version+"\n")
        for path,data in extra:
            z.writestr(path,data)
    return buf.getvalue()


class Manager(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.home=Path(t.name)
        self.root=self.home/"skills"
        self.root.mkdir()
        self.file=self.root/"demo/scripts/demo.py"

    def add(self,version="v1"):
        raw=make(version)
        return m.install(raw,m.sha(raw),self.root,True)

    def test_dry_run(self):
        raw=make()
        self.assertEqual(m.inspect(raw)["name"],"demo")
        self.assertTrue(m.install(raw,m.sha(raw),self.root)["dry_run"])
        self.assertEqual(list(self.root.iterdir()),[])

    def test_install_update_rollback(self):
        self.assertEqual(self.add()["action"],"installed")
        self.assertEqual(self.add()["action"],"unchanged")
        self.assertEqual(self.add("v2")["backups"],1)
        self.assertTrue(m.rollback(self.root,"demo",False)["dry_run"])
        self.assertIn("v2",self.file.read_text())
        m.rollback(self.root,"demo",True)
        self.assertIn("v1",self.file.read_text())
        m.rollback(self.root,"demo",True)
        self.assertIn("v2",self.file.read_text())

    def test_checksum(self):
        with self.assertRaises(m.Stop):
            m.install(make(),"0"*64,self.root,True)
        self.assertFalse(self.file.exists())

    def test_local_edits(self):
        self.add()
        self.add("v2")
        self.file.write_text("versi pribadi")
        with self.assertRaises(m.Stop):
            self.add("v3")
        with self.assertRaises(m.Stop):
            m.rollback(self.root,"demo",True)
        self.assertEqual(self.file.read_text(),"versi pribadi")

    def test_external_install_needs_confirmation(self):
        self.file.parent.mkdir(parents=True)
        self.file.write_text("old")
        with self.assertRaises(m.Stop):
            self.add()
        existing=m.live_status(*m.locations(self.root,"demo"))
        raw=make()
        m.install(raw,m.sha(raw),self.root,True,existing["tree"])
        m.rollback(self.root,"demo",True)
        self.assertEqual(self.file.read_text(),"old")

    def test_recovery_after_failed_update(self):
        self.add()
        with patch.object(m.os,"replace",side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                self.add("v2")
        self.assertIn("v1",self.file.read_text())
        self.assertTrue(m.live_status(*m.locations(self.root,"demo"))["matches"])

    def test_reject_unsafe_archives(self):
        for item in ["../out.py","/abs.py","demo/../out.py","demo/./x.py","demo\\back.txt",
                     "demo/.env","demo/file.exe","demo/.git/cfg.txt","second/other.py",
                     "demo/skill.md","demo/scripts/demo.py/inner.py","demo/NUL.txt"]:
            with self.subTest(item=item),self.assertRaises(m.Stop):
                m.inspect(make(extra=[(item,"test")]))

    def test_reject_secret_and_broken_frontmatter(self):
        for raw in [make(name="other"),make(body="Missing"),make(extra=[("demo/test.txt","ghp_"+"a"*24)])]:
            with self.assertRaises(m.Stop):
                m.inspect(raw)

    def test_special_type(self):
        link=zipfile.ZipInfo("demo/link.py")
        link.create_system=3
        link.external_attr=(stat.S_IFLNK|0o777)<<16
        with self.assertRaises(m.Stop):
            m.inspect(make(extra=[(link,"other.py")]))
        with self.assertRaises(m.Stop):
            m.inspect(make(extra=[("demo/big.txt","x"*(2*1024*1024+1))]))

    def test_fetch_resolves_commit_and_never_overwrites(self):
        calls=[]
        def get(route,private,binary=False):
            calls.append([route,private])
            return make() if binary else json.dumps({"sha":"b"*40}).encode()
        out=self.home/"out.zip"
        info=m.download("owner/repo","release/a","archives/demo.zip",False,out,get)
        self.assertEqual(calls,[["owner/repo/commits/release%2Fa", False],
                                ["owner/repo/contents/archives/demo.zip?ref="+"b"*40,False]])
        self.assertEqual(info["sha256"],m.sha(out.read_bytes()))
        with self.assertRaises(FileExistsError):
            m.download("owner/repo","main","demo.zip",False,out,get)

    def test_wait_for_lock(self):
        dest,hist=m.locations(self.root,"demo")
        with m.lock(hist):
            with self.assertRaises(m.Stop):
                self.add()
        self.assertFalse(dest.exists())

    @unittest.skipUnless(os.name=="posix","needs symlinks")
    def test_symlink_destination(self):
        (self.root/"demo").symlink_to(self.home)
        with self.assertRaises(m.Stop):
            self.add()


if __name__=="__main__":
    unittest.main()
