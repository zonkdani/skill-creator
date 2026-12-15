#!/usr/bin/env python3
"""Root-cause hypothesis generation and failure-pattern comparison.

Generates evidence-backed hypotheses (never marked confirmed without
explicit evidence), builds minimal reproduction plans, and compares
failure signatures. This module never asserts a confirmed root cause.

CLI:
    python3 root_cause.py <traceback-file> [--root PATH] [--json]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trace_parser  # noqa: E402
import error_classifier  # noqa: E402


def generate_hypotheses(parsed: dict, classification: dict, root: str | None = None) -> list:
    """Produce hypotheses with evidence and confidence. confirmed is always
    False unless the caller passes explicit confirming evidence."""
    cat = classification["category"]
    frames = parsed.get("frames", [])
    proj_frames = trace_parser.project_frames(parsed) if root else [
        f for f in frames if f.get("is_project")
    ]
    exc_type = parsed.get("exception_type", "")
    msg = parsed.get("exception_message", "")

    hypotheses = []

    def add(hyp, evidence, confidence):
        hypotheses.append({
            "hypothesis": hyp,
            "evidence": evidence,
            "confidence": confidence,  # low | medium | high
            "confirmed": False,
        })

    if cat == "json_parse":
        add("Payload JSON tidak valid atau tidak sesuai skema.",
            [f"Tipe: {exc_type}", f"Pesan: {msg}"], "high")
        add("Field yang diharapkan hilang atau bertipe salah.",
            ["JsonParseError biasanya berasal dari struktur, bukan sintaks murni."], "medium")
    elif cat in ("http_403",):
        add("Kredensial tidak valid atau tidak punya izin.",
            [f"Status 403 pada pesan: {msg}"], "high")
        add("Token kedaluwarsa atau scope tidak cukup.",
            ["403 berarti autentikasi ada tapi otorisasi ditolak."], "medium")
    elif cat == "http_429":
        add("Rate limit terlampaui.",
            [f"Status 429: {msg}"], "high")
        add("Terlalu banyak request dalam waktu singkat.",
            ["Pola klasik untuk pembatasan laju."], "medium")
    elif cat in ("http_500", "http_502"):
        add("Kesalahan sisi server / gateway.",
            [f"Status {cat}: {msg}"], "high")
        add("Layanan hulu (upstream) tidak sehat.",
            ["502 menunjukkan proxy tidak bisa menjangkau hulu."], "medium")
    elif cat == "timeout":
        add("Operasi melebihi batas waktu.",
            [f"Pesan: {msg}"], "high")
        add("Koneksi lambat atau sumber daya hulu habis.",
            ["Timeout biasanya indikator latensi, bukan bug logika."], "medium")
    elif cat == "dependency_conflict":
        add("Dependensi tidak terinstal atau versi tidak cocok.",
            [f"Tipe: {exc_type}", f"Pesan: {msg}"], "high")
    elif cat == "async_error":
        add("Coroutine tidak di-await atau event loop salah.",
            [f"Tipe: {exc_type}", f"Pesan: {msg}"], "high")
    elif cat == "syntax_error":
        add("Ada kesalahan sintaks pada berkas yang ditunjuk.",
            [f"Pesan: {msg}"], "high")
    elif cat == "logic_error":
        add("Perilaku aktual menyimpang dari yang diharapkan (bug logika).",
            [f"Tipe: {exc_type}", f"Pesan: {msg}"]
            + [f"Frame proyek: {f['file']}:{f['line']}" for f in proj_frames[:2]], "medium")
        add("Input tidak valid atau asumsi kode salah.",
            ["LogicError butuh reproduksi minimal untuk bukti."], "low")
    else:
        add("Penyebab belum teridentifikasi; kumpulkan lebih banyak bukti.",
            [f"Tipe: {exc_type}", f"Pesan: {msg}"], "low")

    # attach project frame evidence to the most likely hypothesis
    if proj_frames:
        hypotheses[0]["evidence"].append(
            "Frame proyek: " + "; ".join(f"{f['file']}:{f['line']}" for f in proj_frames[:3])
        )
    return hypotheses


def confirm_hypothesis(hypothesis: dict, evidence: list) -> dict:
    """Mark a hypothesis confirmed ONLY when explicit evidence is supplied."""
    if evidence:
        hypothesis = dict(hypothesis)
        hypothesis["confirmed"] = True
        hypothesis["evidence"] = list(hypothesis.get("evidence", [])) + list(evidence)
    return hypothesis


def compare_failures(sig_a: str, sig_b: str) -> dict:
    """Compare two error signatures for dedup / pattern matching."""
    return {
        "signature_a": sig_a,
        "signature_b": sig_b,
        "same_signature": sig_a == sig_b,
        "similarity": 1.0 if sig_a == sig_b else 0.0,
    }


def minimal_repro_plan(parsed: dict, classification: dict) -> list:
    """Produce a minimal reproduction plan (steps), not a fix."""
    proj = [f for f in parsed.get("frames", []) if f.get("is_project")]
    entry = proj[0] if proj else (parsed.get("frames") or [{}])[0]
    steps = [
        "1. Catat signature error agar hasil bisa dibandingkan (dedup).",
        f"2. Jalankan ulang dengan input minimal pada {entry.get('file', '?')}:{entry.get('line', '?')}.",
        "3. Kurangi input sampai hanya bagian yang gagal yang tersisa.",
        f"4. Bandingkan perilaku aktual vs yang diharapkan untuk kategori '{0}'.".format(classification["category"]),
        "5. Catat hasil sebagai bukti; jangan klaim akar penyebab tanpa bukti.",
    ]
    return steps


def regression_verification_plan(signature: str, related_tests=None) -> list:
    related_tests = related_tests or []
    steps = [
        "1. Tambahkan tes regresi yang gagal sebelum perbaikan (RED).",
        "2. Terapkan perbaikan minimal.",
        "3. Jalankan tes regresi baru: harus lulus (GREEN).",
        "4. Jalankan seluruh tes terkait modul yang terdampak.",
        f"5. Bandingkan signature baru ({signature}) dengan signature lama; harus berbeda/lenyap.",
    ]
    if related_tests:
        steps.append("6. Tes terkait: " + ", ".join(related_tests[:5]))
    return steps


def analyze_traceback_file(path: str, root: str | None = None) -> dict:
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    parsed = trace_parser.parse_trace(text, root=root)
    classification = error_classifier.classify_exception(
        parsed["exception_type"], parsed["exception_message"], parsed["frames"]
    )
    hypotheses = generate_hypotheses(parsed, classification, root=root)
    return {
        "parsed": parsed,
        "classification": classification,
        "hypotheses": hypotheses,
        "repro_plan": minimal_repro_plan(parsed, classification),
        "regression_plan": regression_verification_plan(classification["signature"]),
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="root_cause", description="Generate evidence-backed root-cause hypotheses.")
    p.add_argument("traceback_file")
    p.add_argument("--root", default=None)
    p.add_argument("--json", action="store_true")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    result = analyze_traceback_file(args.traceback_file, root=args.root)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        c = result["classification"]
        print(f"category: {c['category']}  signature: {c['signature']}")
        print("hypotheses (none confirmed without evidence):")
        for h in result["hypotheses"]:
            print(f"  [{h['confidence']}] {h['hypothesis']} (confirmed={h['confirmed']})")
            for e in h["evidence"]:
                print(f"      evidence: {e}")
        print("repro plan:")
        for s in result["repro_plan"]:
            print(f"  {s}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
