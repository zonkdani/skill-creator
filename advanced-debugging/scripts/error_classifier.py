#!/usr/bin/env python3
"""Error classification and signature deduplication for advanced-debugging.

Classifies exceptions into categories (HTTP status, timeout, JSON parse,
dependency conflict, async, logic, syntax, ...) and produces stable error
signatures for deduplication. Never claims a root cause.

CLI:
    python3 error_classifier.py <traceback-file> [--json]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trace_parser  # noqa: E402

HTTP_STATUS_RE = re.compile(r"\b(4\d\d|5\d\d)\b")

CATEGORIES = {
    "http_403": ("Forbidden", ["403", "forbidden", "permission denied", "access denied"]),
    "http_429": ("RateLimited", ["429", "rate limit", "too many requests", "quota"]),
    "http_500": ("ServerError", ["500", "internal server error"]),
    "http_502": ("BadGateway", ["502", "bad gateway"]),
    "timeout": ("Timeout", ["timed out", "timeout", "deadline exceeded", "connection reset"]),
    "json_parse": ("JsonParseError", ["json", "expecting value", "invalid json", "jsondecodeerror"]),
    "dependency_conflict": ("DependencyConflict", [
        "importerror", "modulenotfounderror", "no module named", "version conflict",
        "incompatible", "requires",
    ]),
    "async_error": ("AsyncError", [
        "asyncio", "coroutine", "await", "event loop", "task was destroyed",
        "runtimeerror: event loop", "not awaited",
    ]),
    "syntax_error": ("SyntaxError", ["syntaxerror", "invalid syntax", "unexpected token"]),
    "logic_error": ("LogicError", [
        "assertionerror", "keyerror", "indexerror", "attributeerror", "typeerror",
        "valueerror", "zero division", "wrong result", "unexpected result",
    ]),
}


def classify_exception(exc_type: str, message: str, frames=None) -> dict:
    """Classify an exception into a category with a stable signature."""
    text = f"{exc_type} {message}".lower()
    exc_type_l = exc_type.lower()

    category = "unknown"
    label = "Unknown"
    hints = []

    if "jsondecodeerror" in exc_type_l or ("json" in text and "expecting" in text):
        category, label = "json_parse", "JsonParseError"
        hints = ["Periksa payload JSON tidak valid; tampilkan karakter sekitar posisi error."]
    elif "timeout" in text or "timed out" in text:
        category, label = "timeout", "Timeout"
        hints = ["Periksa koneksi lambat, retry dengan backoff, atau naikkan batas waktu."]
    elif exc_type_l in ("syntaxerror",) or "syntaxerror" in exc_type_l:
        category, label = "syntax_error", "SyntaxError"
        hints = ["Perbaiki sintaks pada baris yang ditunjuk traceback."]
    elif "modulenotfounderror" in exc_type_l or "importerror" in exc_type_l or "no module named" in text:
        category, label = "dependency_conflict", "DependencyConflict"
        hints = ["Periksa nama modul, versi dependensi, dan environment yang aktif."]
    elif "asyncio" in text or "coroutine" in text or "event loop" in text or "not awaited" in text:
        category, label = "async_error", "AsyncError"
        hints = ["Pastikan coroutine di-await dan berjalan di event loop yang benar."]
    else:
        status = HTTP_STATUS_RE.search(message)
        if status:
            code = status.group(1)
            mapping = {
                "403": ("http_403", "Forbidden", ["Periksa kredensial/izin; 403 berarti autentikasi ditolak."]),
                "429": ("http_429", "RateLimited", ["Terapkan rate limit/backoff; kurangi frekuensi request."]),
                "500": ("http_500", "ServerError", ["Kesalahan sisi server; kumpulkan log server."]),
                "502": ("http_502", "BadGateway", ["Gateway/proxy bermasalah; periksa layanan hulu."]),
            }
            if code in mapping:
                category, label, hints = mapping[code]
            else:
                category, label = "http_error", f"HTTP {code}"
                hints = [f"Tangani status HTTP {code} secara eksplisit."]
        elif exc_type_l.endswith("error") or exc_type_l in (
            "assertionerror", "keyerror", "indexerror", "attributeerror",
            "typeerror", "valueerror",
        ):
            category, label = "logic_error", exc_type
            hints = ["Reproduksi dengan input minimal; bandingkan nilai aktual vs yang diharapkan."]
        else:
            # fall back to keyword table
            for cat, (lbl, keywords) in CATEGORIES.items():
                if any(k in text for k in keywords):
                    category, label = cat, lbl
                    break
            hints = hints or ["Kumpulkan traceback lengkap dan konteks sebelum menyimpulkan penyebab."]

    signature = make_signature(category, exc_type, message)
    return {
        "category": category,
        "label": label,
        "exception_type": exc_type,
        "message": message,
        "signature": signature,
        "hints": hints,
        "frame_count": len(frames or []),
    }


def normalize_message(message: str) -> str:
    """Remove volatile parts (numbers, paths, hex) for stable signatures."""
    m = re.sub(r"0x[0-9a-fA-F]+", "0xADDR", message)
    m = re.sub(r"['\"][^'\"]*['\"]", "STR", m)
    return re.sub(r"\s+", " ", m).strip().lower()


def make_signature(category: str, exc_type: str, message: str) -> str:
    raw = f"{category}|{exc_type}|{normalize_message(message)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def classify_traceback_file(path: str) -> dict:
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    parsed = trace_parser.parse_trace(text)
    return {
        "parsed": parsed,
        "classification": classify_exception(
            parsed["exception_type"], parsed["exception_message"], parsed["frames"]
        ),
    }


def dedup_signatures(classifications: list) -> dict:
    """Group classifications by signature; return signature -> count + samples."""
    groups = {}
    for c in classifications:
        sig = c["signature"]
        g = groups.setdefault(sig, {"signature": sig, "count": 0, "category": c["category"],
                                    "label": c["label"], "samples": []})
        g["count"] += 1
        if len(g["samples"]) < 3:
            g["samples"].append(c["message"][:120])
    return groups


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="error_classifier", description="Classify exceptions and build signatures.")
    p.add_argument("traceback_file")
    p.add_argument("--json", action="store_true")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = classify_traceback_file(args.traceback_file)
    except OSError as exc:
        print(f"error: cannot read traceback file '{args.traceback_file}': {exc.strerror or exc}",
              file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        c = result["classification"]
        print(f"category: {c['category']} ({c['label']})")
        print(f"signature: {c['signature']}")
        print(f"exception: {c['exception_type']}: {c['message']}")
        for h in c["hints"]:
            print(f"  hint: {h}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
