#!/usr/bin/env python3
"""Read-only GitHub ZIP download and reversible installation into an explicit skill root."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from contextlib import contextmanager

MAX = 8 * 1024 * 1024
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
PART = re.compile(r"[a-zA-Z0-9_.-]{1,120}")
SHA = re.compile(r"[a-f0-9]{64}")
SECRETS = re.compile(r"(?i)-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(?:github_pat_|gh[pousr]_|sk-)[\w-]{15,}|"
                     r"\b(?:token|password|access[ _-]?key|secret|api[ _-]?key)\b['\"]?\s*[:=]\s*['\"][^'\"\s]{8,}['\"]")
EXCLUDE = {"__pycache__", ".git", ".vscode", "node_modules", ".venv", ".ssh", ".npmrc", ".netrc"}
EXT = {".md",".txt",".py",".js",".mjs",".json",".yaml",".yml",".toml",".sh",".css",".html",
       ".ts",".csv",".rst",".ini",".tmpl",".sql",".xml",".tsv"}


class Stop(Exception):
    pass


def need(ok, msg):
    if not ok:
        raise Stop(msg)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def name_ok(name):
    need(isinstance(name,str) and len(name)<=64 and NAME.fullmatch(name),"Nama skill tidak valid.")
    return name


def path_ok(path):
    parts=path.split("/")
    need(len(parts)<=12 and len(path)<=240,"Jalur terlalu panjang.")
    for part in parts:
        need(PART.fullmatch(part) and part not in {".",".."} and not part.endswith(".")
             and part.lower() not in EXCLUDE and not part.lower().startswith(".env")
             and not re.fullmatch(r"(?i)(?:con|aux|nul|prn|com[0-9]|lpt[0-9])(?:\..*)?",part),
             "Jalur ZIP tidak aman atau tidak didukung.")
    return parts


def tree_sha(files):
    return sha(json.dumps([(k,sha(files[k])) for k in sorted(files)],separators=(",",":")).encode())


def check_files(name, files):
    need("SKILL.md" in files,"SKILL.md tidak ditemukan.")
    for n,data in files.items():
        path_ok(n)
        need(Path(n).suffix.lower() in EXT or Path(n).name in {"LICENSE","NOTICE"},
             "Hanya berkas sumber teks yang diizinkan.")
        need(len(data)<=2*1024*1024 and b"\0" not in data,"Berkas biner atau terlalu besar.")
        need(not SECRETS.search(data.decode("utf-8")), "Paket mengandung pola kredensial.")
    md=files["SKILL.md"].decode("utf-8-sig").replace("\r\n","\n")
    parts=md.split("\n---\n",1)
    need(md.startswith("---\n") and len(parts)==2 and parts[1].strip(),"Frontmatter atau isi tidak lengkap.")
    fields=re.findall(r"^name:[ \t]*(.+)$",parts[0],re.M)
    desc=re.findall(r"^description:[ \t]*(.+)$",parts[0],re.M)
    need(len(fields)==1 and fields[0].strip().strip("'\"")==name,"Nama folder dan SKILL.md berbeda.")
    need(len(desc)==1 and desc[0].strip().strip("'\""),"Deskripsi wajib terisi.")


def unpack(raw):
    need(0<len(raw)<=MAX,"Ukuran ZIP harus 1 byte hingga 8 MiB.")
    seen=set()
    files={}
    name=None
    total=0
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        need(1<=len(z.infolist())<=256,"Jumlah entri ZIP di luar batas.")
        for info in z.infolist():
            n=info.filename
            need(info.orig_filename==n,"Nama ZIP tidak valid.")
            parts=path_ok(n[:-1] if info.is_dir() else n)
            if not name:
                name=name_ok(parts[0])
            need(parts[0]==name,"ZIP harus memuat tepat satu folder skill.")
            typ=stat.S_IFMT(info.external_attr >> 16)
            need(typ in (0,stat.S_IFDIR if info.is_dir() else stat.S_IFREG),"Tautan atau berkas khusus ditolak.")
            need(not info.flag_bits&1 and info.compress_type in (0,8),"Enkripsi atau kompresi tidak didukung.")
            if info.is_dir():
                continue
            need(len(parts)>=2,"Berkas harus berada di bawah folder skill.")
            rel="/".join(parts[1:])
            need(rel.casefold() not in seen,"Nama berkas ganda.")
            seen.add(rel.casefold())
            total+=info.file_size
            need(info.file_size<=2*1024*1024 and total<=12*1024*1024,
                 "Isi ZIP melebihi batas 2 MiB per berkas atau 12 MiB keseluruhan.")
            files[rel]=z.read(info)
    need(all(not any("/".join(k.split("/")[:x]).casefold() in seen
                          for x in range(1,len(k.split("/")))) for k in files),"Berkas bertabrakan dengan folder.")
    check_files(name,files)
    return name,files


def inspect(raw):
    name,files=unpack(raw)
    return {"name":name,"sha256":sha(raw),"tree":tree_sha(files),"files":sorted(files),
            "code":[k for k in sorted(files) if Path(k).suffix in {".py",".js",".ts",".mjs",".sh"}],
            "notice":"Periksa instruksi dan kode sebelum memasang. Pemeriksaan struktur bukan jaminan keamanan."}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def github_get(route, private, binary=False):
    headers={"Accept":"application/vnd.github.raw+json" if binary else "application/vnd.github+json",
             "User-Agent":"MuseSkillManager/1"}
    if private:
        key=os.environ.get("GITHUB_TOKEN","").strip()
        need(re.fullmatch(r"[!-~]{12,512}",key),"Tidak ada secret GITHUB_TOKEN di host.")
        headers["Authorization"]="Bearer "+key
    req=urllib.request.Request("https://api.github.com/repos/"+route,headers=headers,method="GET")
    try:
        with urllib.request.build_opener(NoRedirect()).open(req,timeout=30) as res:
            data=res.read(MAX+1)
            need(len(data)<=MAX,"Respons terlalu besar.")
            return data
    except urllib.error.HTTPError as e:
        raise Stop("GitHub HTTP %d. Cek izin baca, kuota dan lokasi arsip." % e.code) from None
    except (OSError, urllib.error.URLError):
        raise Stop("GitHub tidak terjangkau. Gunakan ZIP lokal.") from None


def download(repo,ref,path,private,dest,get=github_get):
    need(len(path_ok(repo))==2,"Gunakan format pemilik/repo.")
    path_ok(path)
    need(path.endswith(".zip"),"Ambil ZIP tunggal dari repo.")
    path_ok(ref)
    item=json.loads(get(repo+"/commits/"+urllib.parse.quote(ref,safe=""),private))
    commit=item.get("sha") if isinstance(item,dict) else None
    need(isinstance(commit,str) and re.fullmatch(r"[0-9a-f]{40}",commit),"Commit tidak dapat diverifikasi.")
    data=get(repo+"/contents/"+path+"?ref="+commit,private,True)
    report=inspect(data)
    need(dest.suffix==".zip" and not dest.is_symlink(),"Pilih ZIP baru.")
    with dest.open("xb") as f:
        f.write(data)
    return dict(report,commit=commit,repo=repo,path=path,destination=str(dest))


def disk_tree(folder):
    need(folder.is_dir() and not folder.is_symlink(),"Direktori skill tidak valid.")
    files={}
    size=0
    for item in folder.rglob("*"):
        need(not item.is_symlink(),"Ada tautan simbolis di versi lokal.")
        if item.is_dir():
            continue
        need(item.is_file() and item.stat().st_nlink==1,"Berkas khusus ditolak.")
        rel=item.relative_to(folder)
        if "__pycache__" in rel.parts and item.suffix==".pyc":
            continue
        size+=item.stat().st_size
        need(size<=12*1024*1024 and len(files)<256,"Isi direktori di luar batas.")
        files[rel.as_posix()]=item.read_bytes()
    return tree_sha(files)


def locations(folder,name):
    name_ok(name)
    need(folder.is_absolute() and folder.is_dir() and not folder.is_symlink(),"Pilih direktori skill absolut yang sudah ada.")
    root=folder.resolve()
    need(root!=Path(root.anchor) and root!=Path.home().resolve(), "Gunakan folder khusus skill.")
    target=root/name
    store=root.parent/(".muse-versions-"+sha(str(root).encode())[:12])
    history=store/name
    need(not any(p.is_symlink() for p in (target,store,history,history/"state.json")),"Lokasi bertautan ditolak.")
    return target,history


@contextmanager
def lock(history):
    history.parent.mkdir(mode=0o700,exist_ok=True)
    history.mkdir(mode=0o700,exist_ok=True)
    marker=history/"busy"
    try:
        marker.mkdir()
    except FileExistsError:
        raise Stop("Sedang berjalan atau operasi sebelumnya terganggu. Periksa riwayat.") from None
    try:
        yield
    finally:
        marker.rmdir()


def state_at(history):
    state=history/"state.json"
    if not state.exists():
        return None
    need(state.is_file() and state.stat().st_size<=1024*1024,"Riwayat tidak valid.")
    obj=json.loads(state.read_bytes())
    need(type(obj) is dict and SHA.fullmatch(obj["current"]) and type(obj["previous"]) is list,
         "Riwayat rusak.")
    for prev in obj["previous"]:
        need(re.fullmatch(r"v-[0-9a-f]{32}",prev["dir"]) and SHA.fullmatch(prev["tree"]),
             "Referensi riwayat rusak.")
    return obj


def live_status(target,history):
    state=state_at(history)
    live=disk_tree(target) if target.exists() else None
    return {"name":target.name,"installed":live is not None,"tree":live,
            "managed":bool(state),"matches":bool(state and state["current"]==live),
            "backups":len(state["previous"]) if state else 0}


def swap(target,history,stage,old,new,previous):
    ident="v-"+uuid.uuid4().hex
    backup=history/ident
    if old:
        need(disk_tree(target)==old,"Versi lokal telah berubah.")
        target.rename(backup)
    else:
        need(not target.exists(),"Tujuan sudah ada.")
    placed=False
    try:
        stage.rename(target)
        placed=True
        need(disk_tree(target)==new,"Verifikasi pemasangan gagal.")
        state={"current":new,"previous":previous}
        if old:
            state["previous"]=previous+[{"dir":ident,"tree":old}]
        with tempfile.NamedTemporaryFile("w",dir=history,delete=False,encoding="utf-8") as f:
            json.dump(state,f)
        os.replace(f.name,history/"state.json")
    except BaseException:
        if placed:
            target.rename(stage)
        if old:
            backup.rename(target)
        raise


def install(raw,expected,folder,apply=False,adopt=None):
    need(sha(raw)==expected,"SHA-256 tidak cocok.")
    name,files=unpack(raw)
    dest,hist=locations(folder,name)
    new=tree_sha(files)
    if not apply:
        return dict(live_status(dest,hist),dry_run=True,candidate=new)
    with lock(hist):
        status=live_status(dest,hist)
        old=status["tree"]
        state=state_at(hist)
        need(not state or status["matches"],"Perubahan lokal terdeteksi. Simpan dan periksa dahulu.")
        if old and not state:
            need(adopt==old,"Skill lama belum dikelola. Periksa status dan setujui hash lewat --adopt-tree.")
        if new==old and state:
            return dict(status,action="unchanged")
        with tempfile.TemporaryDirectory(prefix="stage-",dir=hist) as tmp:
            stage=Path(tmp)/"candidate"
            stage.mkdir()
            for path,data in files.items():
                file=stage/path
                file.parent.mkdir(parents=True,exist_ok=True)
                with file.open("xb") as out:
                    out.write(data)
            need(disk_tree(stage)==new,"Isi sementara berbeda.")
            swap(dest,hist,stage,old,new,state["previous"] if state else [])
        return dict(live_status(dest,hist),action="updated" if old else "installed")


def rollback(folder,name,apply):
    dest,hist=locations(folder,name)
    initial=state_at(hist)
    need(initial and initial["previous"],"Tidak ada versi sebelumnya.")
    if not apply:
        return dict(live_status(dest,hist),dry_run=True,candidate=initial["previous"][-1]["tree"])
    with lock(hist):
        state=state_at(hist)
        need(state==initial,"Riwayat berubah. Periksa ulang.")
        backup=state["previous"][-1]
        staged=hist/backup["dir"]
        need(disk_tree(staged)==backup["tree"],"Isi cadangan berubah.")
        swap(dest,hist,staged,state["current"],backup["tree"],state["previous"][:-1])
        return dict(live_status(dest,hist),action="rolled_back")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="action",required=True)
    for cmd in ("inspect","fetch","install","status","rollback"):
        a=sub.add_parser(cmd)
        if cmd=="fetch":
            for name in ("repo","ref","path","out"):
                a.add_argument("--"+name,required=True)
            a.add_argument("--private",action="store_true")
        if cmd in ("install","inspect"):
            a.add_argument("zip",type=Path)
        if cmd in ("status","rollback"):
            a.add_argument("name")
        if cmd in ("status","install","rollback"):
            a.add_argument("--root",required=True,type=Path)
        if cmd in ("install","rollback"):
            a.add_argument("--apply",action="store_true")
        if cmd=="install":
            a.add_argument("--sha256",required=True)
            a.add_argument("--adopt-tree")
    a=p.parse_args()
    if a.action=="fetch":
        return download(a.repo,a.ref,a.path,a.private,Path(a.out))
    if a.action=="status":
        return live_status(*locations(a.root,a.name))
    if a.action=="rollback":
        return rollback(a.root,a.name,a.apply)
    need(a.zip.is_file() and not a.zip.is_symlink() and a.zip.stat().st_size<=MAX, "ZIP tidak dapat dibaca.")
    raw=a.zip.read_bytes()
    return inspect(raw) if a.action=="inspect" else install(raw,a.sha256,a.root,a.apply,a.adopt_tree)


if __name__=="__main__":
    os.umask(0o077)
    try:
        print(json.dumps(main(),ensure_ascii=False))
    except (Stop,OSError,ValueError,TypeError,KeyError,RuntimeError,zipfile.BadZipFile,EOFError) as e:
        print(json.dumps({"error":str(e) if isinstance(e,Stop) else "Periksa arsip, jalur, izin, dan riwayat lokal."}))
        sys.exit(2)
