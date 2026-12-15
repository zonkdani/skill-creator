#!/usr/bin/env python3
"""Local project staging, repeatable checks, change reports and verified exports."""
import argparse
import datetime as dt
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile

SKIP = {".git", ".hg", ".svn", ".venv", "venv", "node_modules", ".pytest_cache",
        ".mypy_cache", "__pycache__", ".next", ".cache", ".tox", ".idea", ".DS_Store"}
SENSITIVE = {".npmrc", ".netrc", ".pypirc", "id_rsa", "id_ed25519", "credentials.json",
             "secrets.json", "secrets.yaml", ".envrc", "auth.json"}
PATTERN = re.compile(
    r"(?i)-----BEGIN [ A-Z]*PRIVATE KEY-----|\b(?:gh[pousr]_|github_pat_|sk-)[a-z0-9_-]{14,}|"
    r"\b(?:token|api[ _-]?key|password|secret|seed[ _-]?phrase|private[ _-]?key)\b"
    r"['\"]?\s*[:=]\s*['\"][^'\"\s]{8,}['\"]|\bBearer\s+[a-z0-9._-]{15,}")
LIMIT = 1024 * 1024


class Fault(Exception):
    pass


def need(value, reason):
    if not value:
        raise Fault(reason)


def sha(value):
    return hashlib.sha256(value).hexdigest()


def clean(text):
    need(not PATTERN.search(text), "Ada indikasi kredensial. Bersihkan dahulu.")
    return text


def read_tree(folder):
    need(folder.is_dir() and not folder.is_symlink(), "Perlu direktori biasa.")
    files, total = {}, 0

    def visit(p, depth):
        nonlocal total
        need(depth <= 20, "Direktori terlalu dalam.")
        for child in sorted(p.iterdir()):
            name = child.name
            if name in SKIP or name.endswith((".pyc", ".pyo")):
                continue
            need(not child.is_symlink(), "Tautan simbolis tidak didukung.")
            need(name.lower() not in SENSITIVE and not name.lower().startswith(".env")
                 and child.suffix.lower().lstrip(".") not in {"pem", "key", "p12", "pfx", "db", "sqlite", "sqlite3"}
                 and not any(ord(c) < 32 or c in "\\:" for c in name),
                 "Keluarkan data privat dan nama berkas tidak aman dari sumber.")
            if child.is_dir():
                visit(child, depth+1)
                continue
            need(child.is_file() and child.stat().st_size <= LIMIT, "Perlu berkas biasa maksimal 1 MiB.")
            data = child.read_bytes()
            total += len(data)
            need(len(files) < 500 and total <= 12*LIMIT, "Batas 500 berkas dan 12 MiB.")
            need(b"\x00" not in data, "Pilih proyek teks UTF-8 tanpa data biner.")
            clean(data.decode("utf-8"))
            files[child.relative_to(folder).as_posix()] = data
    visit(folder, 0)
    return files


def digest(files):
    return sha(json.dumps([(n, sha(files[n])) for n in sorted(files)]).encode())


def save(path, obj):
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(f.name, path)


def copy_to(files, target):
    target.mkdir(mode=0o700)
    for name, data in files.items():
        out = target / name
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)


def start(ws, args):
    need(not ws.exists(), "Gunakan direktori kerja baru atau lanjutkan lewat status.")
    src = Path(args.source).resolve() if args.source else None
    if src:
        need(src not in (ws, *ws.parents), "Tempat kerja harus di luar direktori sumber.")
    need(args.goal.strip() and all(t.strip() for t in args.accept), "Tujuan dan kriteria harus terisi.")
    plan = {"goal": clean(args.goal), "acceptance": [clean(a) for a in args.accept]}
    baseline = read_tree(src) if src else {}
    ws.mkdir(mode=0o700, parents=True)
    for sub in ("original", "work"):
        copy_to(baseline, ws/sub)
    plan["baseline_sha256"] = digest(baseline)
    save(ws/"plan.json", plan)
    return {"edit_only": str(ws/"work"), "files": len(baseline), **plan}


def snapshot(ws):
    plan = json.loads((ws/"plan.json").read_text(encoding="utf-8"))
    original = read_tree(ws/"original")
    need(digest(original) == plan["baseline_sha256"], "Salinan awal berubah. Hentikan perbandingan.")
    current = read_tree(ws/"work")
    return plan, original, current


def changes(old, new):
    return {"added": sorted(new.keys()-old.keys()), "removed": sorted(old.keys()-new.keys()),
            "modified": sorted(k for k in old.keys() & new.keys() if old[k] != new[k])}


def diff_text(old, new):
    lines = []
    for key in sorted(old.keys() | new.keys()):
        if old.get(key) == new.get(key):
            continue
        a, b = (x.get(key, b"").decode().splitlines(True) for x in (old, new))
        if len(a)+len(b) > 12000:
            lines.append("Tinjau manual berkas besar " + key + "\n")
            continue
        for line in difflib.unified_diff(a, b, "a/"+key if key in old else "/dev/null",
                                       "b/"+key if key in new else "/dev/null"):
            lines.append(line if line.endswith("\n") else line+"\n\\ No newline at end of file\n")
    return "".join(lines)


def static_checks(files):
    problems = []
    for name, data in files.items():
        try:
            if name.endswith(".py"):
                compile(data, name, "exec", dont_inherit=True)
            elif name.endswith(".json"):
                json.loads(data)
        except (SyntaxError, ValueError, RecursionError) as e:
            problems.append({"file": name, "line": getattr(e,"lineno",None), "kind": type(e).__name__})
    return problems


# Invoke only after review. A temporary directory is not a security sandbox.
RUNNER = """
import contextlib,io,json,os,sys,unittest
sys.path.insert(0, os.getcwd())
suite=unittest.defaultTestLoader.discover("tests")
with open(os.devnull,"w") as quiet, contextlib.redirect_stdout(quiet), contextlib.redirect_stderr(quiet):
    r=unittest.TextTestRunner(stream=quiet,verbosity=0).run(suite)
failed=[str(c.id())[:150] for c,_ in (r.errors+r.failures)]
print(json.dumps(dict(total=r.testsRun,skipped=len(r.skipped),expected_failures=len(r.expectedFailures),
    failed=failed[:20],unexpected=len(r.unexpectedSuccesses),ok=r.wasSuccessful())))
"""


def unit_checks(files, timeout):
    if not any(n.startswith("tests/") and Path(n).name.startswith("test") and n.endswith(".py") for n in files):
        return {"ok": False, "reason": "Tidak ada tests/test*.py"}
    with tempfile.TemporaryDirectory(prefix="muse-tests-") as tmp:
        cwd = Path(tmp)/"project"
        copy_to(files, cwd)
        env = {k: tmp for k in ("HOME", "TMPDIR", "TEMP", "TMP")}
        if os.name == "nt":
            env["SystemRoot"] = os.environ.get("SystemRoot", "")
        try:
            with tempfile.TemporaryFile() as stream:
                run = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", RUNNER],
                    cwd=cwd, env=env, timeout=timeout, stdin=subprocess.DEVNULL,
                    stdout=stream, stderr=subprocess.DEVNULL, check=False)
                stream.seek(0)
                report = json.loads(stream.read(32768))
            if run.returncode or type(report) is not dict or not isinstance(report["total"], int):
                return {"ok":False,"reason":"Proses tes tidak lengkap"}
            if report["total"] <= report["skipped"] + report["expected_failures"]:
                report.update(ok=False, reason="Tidak ada tes yang benar-benar lulus.")
            return report
        except subprocess.TimeoutExpired:
            return {"ok":False,"reason":"Batas waktu tes terlampaui"}
        except (ValueError, KeyError, TypeError):
            return {"ok":False,"reason":"Bukti tes tidak dapat dibaca"}


def verify(ws, before, candidate, args):
    report = {"tree":digest(candidate), "changes":changes(before,candidate),
              "time_utc":dt.datetime.now(dt.timezone.utc).isoformat(),
              "syntax": static_checks(candidate), "status":"unchecked"}
    if report["syntax"] or not candidate:
        report["status"] = "failed"
    elif args.run_tests:
        tests = unit_checks(candidate, args.timeout)
        report.update(tests=tests, status="passed" if tests.get("ok") is True else "failed")
    else:
        report["status"] = "static-only"
    save(ws/"report.json", report)
    patch = ws/"changes.diff"
    need(not patch.is_symlink(), "Tujuan diff tidak valid.")
    patch.write_text(diff_text(before,candidate),encoding="utf-8")
    return report


def export(ws, files, output, report, draft):
    need(files, "Belum ada isi proyek.")
    status = report.get("status", "unchecked") if report.get("tree")==digest(files) else "stale"
    need(status=="passed" or draft, "Hasil tes belum lulus atau kode berubah. Uji ulang atau ekspor draf.")
    path = Path(output).absolute()
    need(path.suffix==".zip" and not path.exists() and not path.is_symlink(), "Pilih nama ZIP baru.")
    target = path.resolve()
    need(all(folder not in target.parents for folder in (ws/"work", ws/"original")), "Simpan di luar sumber.")
    if draft:
        need(path.name.endswith("-draft.zip"), "Beri nama berakhiran -draft.zip.")
    with zipfile.ZipFile(path,"x",compression=zipfile.ZIP_DEFLATED) as z:
        for name in sorted(files):
            z.writestr(name,files[name])
    with zipfile.ZipFile(path) as z:
        need(z.testzip() is None and digest({k:z.read(k) for k in z.namelist()})==digest(files),
             "Gagal memverifikasi ZIP.")
    return {"archive":str(path),"sha256":sha(path.read_bytes()),"draft":draft,"test_status":status}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="action",required=True)
    for cmd in ("start","status","check","export"):
        a=sub.add_parser(cmd)
        a.add_argument("workspace")
        if cmd=="start":
            a.add_argument("--source")
            a.add_argument("--goal",required=True)
            a.add_argument("--accept",action="append",required=True)
        elif cmd=="check":
            a.add_argument("--run-tests", action="store_true", help="Run reviewed Python tests")
            a.add_argument("--timeout",type=int,default=30,choices=range(1,121),metavar="SECONDS")
        elif cmd=="export":
            a.add_argument("--out",required=True)
            a.add_argument("--draft",action="store_true")
    args=p.parse_args()
    os.umask(0o077)
    ws=Path(args.workspace).resolve()
    if args.action=="start":
        return start(ws,args)
    plan, before, current=snapshot(ws)
    if args.action=="check":
        return verify(ws,before,current,args)
    report_path=ws/"report.json"
    report=json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else {}
    if args.action=="export":
        return export(ws,current,args.out,report,args.draft)
    return {"plan":plan,"changes":changes(before,current),"last_check":report.get("status","none"),
            "current":report.get("tree")==digest(current)}


if __name__=="__main__":
    try:
        answer=main()
        print(json.dumps(answer,ensure_ascii=False))
        sys.exit(1 if answer.get("status")=="failed" else 0)
    except (OSError,ValueError,KeyError,Fault,zipfile.BadZipFile,TypeError,RecursionError) as e:
        print(json.dumps({"error":str(e) if isinstance(e,Fault) else "Periksa data, direktori, UTF-8 dan izin."}))
        sys.exit(2)
