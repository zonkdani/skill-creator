#!/usr/bin/env python3
"""Checkpoint, backup, verify, and rollback for safe repairs.

Stdlib only. Backups are additive: this module never deletes or overwrites a
file without first preserving the current content inside the state directory.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import time
import uuid

STATE_SUBDIR = "checkpoints"
MANIFEST_NAME = "checkpoint.json"


def default_state_dir():
    return os.path.abspath(".self-healing")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")


def _validate_id(checkpoint_id):
    if not isinstance(checkpoint_id, str) or not _ID_RE.fullmatch(checkpoint_id):
        raise ValueError(f"invalid checkpoint id: {checkpoint_id!r}")
    return checkpoint_id


def _contained(base, *parts):
    """Join parts under base, rejecting absolute/traversal escapes."""
    base = os.path.abspath(base)
    target = os.path.abspath(os.path.join(base, *parts))
    if os.path.commonpath([base, target]) != base:
        raise ValueError(f"path {target!r} escapes {base!r}")
    return target


def _safe_relpath(path, root):
    root = os.path.abspath(root)
    target = os.path.abspath(path)
    if os.path.commonpath([root, target]) != root:
        raise ValueError(f"path {path!r} is outside the checkpoint root {root!r}")
    return os.path.relpath(target, root)


def create_checkpoint(state_dir, files, label=""):
    """Copy files into a new checkpoint and write a SHA-256 manifest.

    Returns the checkpoint id. Raises if a file is missing or inside the
    state dir itself (checkpointing our own state would recurse).
    """
    state_dir = os.path.abspath(state_dir)
    files = [os.path.abspath(f) for f in files]
    if not files:
        raise ValueError("no files given to checkpoint")
    for f in files:
        if not os.path.isfile(f):
            raise FileNotFoundError(f"cannot checkpoint missing file: {f}")
        if os.path.commonpath([state_dir, f]) == state_dir:
            raise ValueError(f"refusing to checkpoint state dir file: {f}")

    root = os.path.commonpath(files)
    if not os.path.isdir(root):
        root = os.path.dirname(root)
    cp_id = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
    cp_dir = os.path.join(state_dir, STATE_SUBDIR, cp_id)
    os.makedirs(cp_dir, exist_ok=False)

    entries = []
    for f in files:
        rel = _safe_relpath(f, root)
        dest = os.path.join(cp_dir, "files", rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copy2(f, dest)
        entries.append({"path": f, "rel": rel, "sha256": sha256_file(f), "size": os.path.getsize(f)})

    manifest = {
        "id": cp_id,
        "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "label": label,
        "root": root,
        "files": entries,
    }
    with open(os.path.join(cp_dir, MANIFEST_NAME), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)
    return cp_id


def list_checkpoints(state_dir):
    """Return manifests of all checkpoints, newest first."""
    base = os.path.join(os.path.abspath(state_dir), STATE_SUBDIR)
    out = []
    if not os.path.isdir(base):
        return out
    for name in sorted(os.listdir(base), reverse=True):
        mpath = os.path.join(base, name, MANIFEST_NAME)
        if os.path.isfile(mpath):
            with open(mpath, encoding="utf-8") as fh:
                out.append(json.load(fh))
    return out


def _load_manifest(state_dir, checkpoint_id):
    _validate_id(checkpoint_id)
    mpath = os.path.join(os.path.abspath(state_dir), STATE_SUBDIR, checkpoint_id, MANIFEST_NAME)
    if not os.path.isfile(mpath):
        raise FileNotFoundError(f"no checkpoint with id {checkpoint_id!r}")
    with open(mpath, encoding="utf-8") as fh:
        manifest = json.load(fh)
    if not isinstance(manifest, dict) or manifest.get("id") != checkpoint_id \
            or not isinstance(manifest.get("files"), list) \
            or not isinstance(manifest.get("root"), str) \
            or not os.path.isabs(manifest["root"]):
        raise ValueError("checkpoint manifest is malformed or mismatched")
    for entry in manifest["files"]:
        if not isinstance(entry, dict) or not all(
                isinstance(entry.get(k), str) for k in ("path", "rel", "sha256")):
            raise ValueError("checkpoint manifest entry is malformed")
    return manifest


def verify_checkpoint(state_dir, checkpoint_id):
    """Re-hash checkpointed files and compare with the manifest."""
    manifest = _load_manifest(state_dir, checkpoint_id)
    results = []
    for entry in manifest["files"]:
        src = _contained(os.path.join(os.path.abspath(state_dir), STATE_SUBDIR, checkpoint_id, "files"), entry["rel"])
        ok = os.path.isfile(src) and sha256_file(src) == entry["sha256"]
        results.append({"rel": entry["rel"], "ok": ok})
    return {"id": checkpoint_id, "all_ok": all(r["ok"] for r in results), "files": results}


def rollback(state_dir, checkpoint_id):
    """Restore files from a checkpoint.

    Before overwriting any existing target file, its current content is
    preserved under <cp>/pre-rollback/ so the rollback itself is reversible.
    Nothing is deleted. Returns a report dict.
    """
    state_dir = os.path.abspath(state_dir)
    manifest = _load_manifest(state_dir, checkpoint_id)
    cp_dir = os.path.join(state_dir, STATE_SUBDIR, checkpoint_id)
    restored = []
    for entry in manifest["files"]:
        src = _contained(os.path.join(cp_dir, "files"), entry["rel"])
        if not os.path.isfile(src):
            raise FileNotFoundError(f"checkpoint file missing: {entry['rel']}")
        if sha256_file(src) != entry["sha256"]:
            raise RuntimeError(f"checkpoint file failed integrity check: {entry['rel']}")
        target = os.path.abspath(entry["path"])
        if os.path.commonpath([manifest["root"], target]) != manifest["root"]:
            raise ValueError(f"rollback target outside checkpoint root: {entry['path']!r}")
        if os.path.isfile(target):
            backup = _contained(os.path.join(cp_dir, "pre-rollback"), entry["rel"])
            os.makedirs(os.path.dirname(backup), exist_ok=True)
            shutil.copy2(target, backup)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copy2(src, target)
        restored.append(entry["rel"])
    report = {"id": checkpoint_id, "restored": restored, "rolled_back_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    with open(os.path.join(cp_dir, "rollback.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="Checkpoint, verify, list, and roll back files.")
    parser.add_argument("--state-dir", default=default_state_dir())
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_create = sub.add_parser("create", help="Back up files into a new checkpoint")
    p_create.add_argument("--files", nargs="+", required=True)
    p_create.add_argument("--label", default="")

    sub.add_parser("list", help="List checkpoints")

    p_verify = sub.add_parser("verify", help="Verify checkpoint integrity")
    p_verify.add_argument("--checkpoint", required=True)

    p_rb = sub.add_parser("rollback", help="Restore files from a checkpoint")
    p_rb.add_argument("--checkpoint", required=True)

    args = parser.parse_args(argv)
    try:
        if args.cmd == "create":
            cp_id = create_checkpoint(args.state_dir, args.files, args.label)
            print(json.dumps({"created": cp_id}, indent=2))
            return 0
        if args.cmd == "list":
            print(json.dumps(list_checkpoints(args.state_dir), indent=2))
            return 0
        if args.cmd == "verify":
            report = verify_checkpoint(args.state_dir, args.checkpoint)
            print(json.dumps(report, indent=2))
            return 0 if report["all_ok"] else 1
        if args.cmd == "rollback":
            print(json.dumps(rollback(args.state_dir, args.checkpoint), indent=2))
            return 0
    except (ValueError, FileNotFoundError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
