#!/usr/bin/env python3
"""Traceback and stack-trace parsing for the advanced-debugging skill.

Parses Python tracebacks and JavaScript/Node.js stack traces into
structured frames. Pure text parsing; never executes the traced code.

CLI:
    python3 trace_parser.py parse <traceback-file> [--root PATH] [--json]
    python3 trace_parser.py classify <traceback-file> [--json]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

PY_FRAME_RE = re.compile(
    r'^\s*File "(?P<file>[^"]+)", line (?P<line>\d+), in (?P<func>.+)$', re.MULTILINE
)
JS_FRAME_RE = re.compile(
    r'^\s*at\s+(?P<func>[^\s(]+)?\s*\(?(?P<file>[^():]+):(?P<line>\d+):(?P<col>\d+)\)?', re.MULTILINE
)
EXC_LINE_RE = re.compile(r"^(?P<type>[A-Za-z_][A-Za-z0-9_.]*)(\(\))?:?\s*(?P<msg>.*)$")


def parse_python_traceback(text: str, root: str | None = None) -> dict:
    """Parse a Python traceback into structured frames + exception info."""
    lines = text.splitlines()
    frames = []
    for i, line in enumerate(lines):
        m = PY_FRAME_RE.match(line)
        if not m:
            continue
        code = ""
        j = i + 1
        while j < len(lines) and lines[j].startswith((" ", "\t")):
            if lines[j].strip():
                code = lines[j].strip()
            j += 1
        frames.append({
            "language": "python",
            "file": m.group("file"),
            "line": int(m.group("line")),
            "function": m.group("func").strip(),
            "code": code,
            "is_project": _is_project_frame(m.group("file"), root),
        })

    exc_type = "UnknownError"
    exc_msg = ""
    # unittest output ends with a footer (Ran N tests / FAILED / OK /
    # separators / FAIL: headers), so the last line is NOT the exception.
    # Scan from the bottom for the last plausible exception line instead.
    footer_re = re.compile(
        r"^(FAILED\b.*|OK\b.*|Ran \d+ tests?\b.*|[-=]{3,}|(FAIL|ERROR):\s.*|"
        r"Traceback \(most recent call last\):?|During handling of the above "
        r"exception.*|The above exception was the direct cause.*)$")
    known_exc = {
        "AssertionError", "ValueError", "TypeError", "KeyError", "IndexError",
        "AttributeError", "NameError", "ImportError", "ModuleNotFoundError",
        "RuntimeError", "OSError", "IOError", "FileNotFoundError",
        "PermissionError", "TimeoutError", "ConnectionError", "SyntaxError",
        "IndentationError", "ZeroDivisionError", "StopIteration",
        "NotImplementedError", "RecursionError", "MemoryError", "Exception",
        "KeyboardInterrupt", "SystemExit", "GeneratorExit",
    }
    candidates = []
    for ln in lines:
        s = ln.strip()
        if not s or ln[:1].isspace() or footer_re.match(s) or s.startswith("File "):
            continue
        em = EXC_LINE_RE.match(s)
        if em and em.group("type"):
            candidates.append((em.group("type"), em.group("msg").strip()))
    chosen = None
    for typ, msg in reversed(candidates):
        base = typ.rsplit(".", 1)[-1]
        if base in known_exc or base.endswith(("Error", "Exception", "Warning")):
            chosen = (typ, msg)
            break
    if chosen is None and candidates:
        chosen = candidates[-1]
    if chosen:
        exc_type, exc_msg = chosen
    return {
        "language": "python",
        "frames": frames,
        "exception_type": exc_type,
        "exception_message": exc_msg,
    }


def parse_js_stack(text: str, root: str | None = None) -> dict:
    """Parse a JavaScript/Node.js stack trace into structured frames."""
    frames = []
    exc_type = None
    exc_msg = ""
    for line in text.splitlines():
        m = JS_FRAME_RE.match(line)
        if m:
            frames.append({
                "language": "javascript",
                "file": m.group("file").strip(),
                "line": int(m.group("line")),
                "column": int(m.group("col")),
                "function": (m.group("func") or "<anonymous>").strip(),
                "is_project": _is_project_frame(m.group("file").strip(), root),
            })
    non_frames = [
        ln.strip() for ln in text.splitlines()
        if ln.strip() and not JS_FRAME_RE.match(ln) and not ln.strip().startswith("at ")
    ]
    if non_frames:
        first = non_frames[0]
        parts = first.split(":", 1)
        exc_type = parts[0].strip() or "Error"
        exc_msg = parts[1].strip() if len(parts) > 1 else ""
    return {
        "language": "javascript",
        "frames": frames,
        "exception_type": exc_type or "Error",
        "exception_message": exc_msg,
    }


def _is_project_frame(file_path: str, root: str | None) -> bool:
    if not root:
        return False
    try:
        rp = Path(file_path).resolve()
        rr = Path(root).resolve()
        rp.relative_to(rr)
        return True
    except (ValueError, OSError):
        return False


def detect_language(text: str) -> str:
    if "Traceback (most recent call last)" in text or PY_FRAME_RE.search(text):
        return "python"
    if JS_FRAME_RE.search(text):
        return "javascript"
    return "unknown"


def parse_trace(text: str, root: str | None = None) -> dict:
    lang = detect_language(text)
    if lang == "python":
        return parse_python_traceback(text, root=root)
    if lang == "javascript":
        return parse_js_stack(text, root=root)
    return {
        "language": "unknown",
        "frames": [],
        "exception_type": "UnknownError",
        "exception_message": text.strip()[:200],
    }


def project_frames(parsed: dict) -> list:
    return [f for f in parsed["frames"] if f.get("is_project")]


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="trace_parser", description="Parse tracebacks and stack traces.")
    sub = p.add_subparsers(dest="command", required=True)
    pp = sub.add_parser("parse", help="Parse a traceback file.")
    pp.add_argument("traceback_file")
    pp.add_argument("--root", default=None, help="Project root for project-frame detection")
    pp.add_argument("--json", action="store_true")
    pp.set_defaults(func=_cmd_parse)
    return p


def _read(path: str) -> str:
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def _cmd_parse(args) -> int:
    text = _read(args.traceback_file)
    parsed = parse_trace(text, root=args.root)
    if args.json:
        print(json.dumps(parsed, indent=2))
    else:
        print(f"language: {parsed['language']}")
        print(f"exception: {parsed['exception_type']}: {parsed['exception_message']}")
        for f in parsed["frames"]:
            proj = " [project]" if f.get("is_project") else ""
            print(f"  {f['file']}:{f['line']} in {f['function']}{proj}")
    return 0


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
