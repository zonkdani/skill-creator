#!/usr/bin/env python3
"""Offline project snapshot, static import checks and guarded replacement."""
import ast
import hashlib
import io
import os
import stat
import symtable
import sys
import tempfile
import tokenize
from pathlib import Path

from rename import Blocked


def snapshot(root):
    files = {}

    def fail(error):
        raise error

    for folder, dirs, names in os.walk(root, onerror=fail):
        dirs[:] = sorted(d for d in dirs if d not in {".git", "__pycache__"})
        for name in dirs:
            if (Path(folder) / name).is_symlink():
                raise Blocked("symlink")
        for name in sorted(names):
            if not name.endswith(".py"):
                continue
            path = Path(folder) / name
            if path.is_symlink() or not path.is_file():
                raise Blocked("invalid_file")
            files[path.relative_to(root)] = path.read_bytes()
    if not files:
        raise Blocked("empty_project")
    return files


def fingerprint(files, target, updated):
    digest = hashlib.sha256()
    def add(path, data):
        for part in (path.as_posix().encode(), data):
            digest.update(len(part).to_bytes(8, "big"))
            digest.update(part)
    add(target, updated)
    for path in sorted(files):
        add(path, files[path])
    return digest.hexdigest()


def module_name(path):
    parts = path.with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def check_imports(files, renamed=None):
    """Closed world: local modules and top-level stdlib names only."""
    exports = {}
    packages = set()
    trees = {}
    for path, data in files.items():
        name = module_name(path)
        if name in exports:
            raise Blocked("duplicate_module")
        encoding, _ = tokenize.detect_encoding(io.BytesIO(data).readline)
        if encoding != "utf-8":
            raise Blocked("unsupported_encoding")
        source = data.decode()
        tree = ast.parse(source)
        # Compile for validation only, including illegal returns and bindings.
        compile(tree, "<source>", "exec", dont_inherit=True)
        symbols = symtable.symtable(source, "<source>", "exec").get_symbols()
        exports[name] = {s.get_name() for s in symbols if s.is_imported() or s.is_assigned()}
        packages.update(".".join(p.parts) for p in path.parents if p.parts)
        trees[path] = tree

    local = packages | set(exports)
    for path, tree in trees.items():
        for node in ast.walk(tree):
            if renamed and isinstance(node, ast.Attribute) and node.attr == renamed:
                raise Blocked("possible_attribute_reference")
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    if alias.name not in local and (top in local or top not in sys.stdlib_module_names):
                        raise Blocked("broken_import")
            if not isinstance(node, ast.ImportFrom):
                continue
            if any(alias.name == "*" for alias in node.names):
                raise Blocked("wildcard_import")
            base = node.module or ""
            if node.level:
                parent = path.parent.parts
                if node.level > len(parent):
                    raise Blocked("broken_relative_import")
                prefix = parent[:len(parent) + 1 - node.level]
                base = ".".join((*prefix, base)) if base else ".".join(prefix)
            top = base.split(".")[0]
            if not node.level and top not in local and top in sys.stdlib_module_names:
                continue
            if base not in local:
                raise Blocked("broken_import")
            for alias in node.names:
                if alias.name not in exports.get(base, ()) and base + "." + alias.name not in local:
                    raise Blocked("broken_import")
    return trees


def replace(root, files, target, data):
    path = root / target
    if snapshot(root) != files:
        raise Blocked("stale_project")
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise Blocked("unsafe_target")
    handle = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temp = Path(handle.name)
    try:
        with handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
            os.chmod(temp, stat.S_IMODE(info.st_mode) & 0o777)
        if path.is_symlink() or path.read_bytes() != files[target]:
            raise Blocked("stale_project")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
