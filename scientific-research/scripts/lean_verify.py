#!/usr/bin/env python3
"""Lean 4 formal theorem proving (optional engine).

Writes the proof to a .lean file and, when `lean` (Lean 4) is installed,
runs it and reports the real compiler output. When Lean is not installed the
proof is saved and the result is marked "not-executed" — a proof that was
never checked is never reported as proven.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys


def lean_available():
    return shutil.which("lean") is not None


def run_proof(proof_source, out_path):
    """Write proof_source to out_path and run `lean <file>` if available."""
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(proof_source)
    if not lean_available():
        return {"status": "not-executed", "reason": "Lean 4 (`lean`) not installed",
                "proof_file": os.path.abspath(out_path),
                "hint": "install via elan (https://lean-lang.org) or your package manager"}
    try:
        proc = subprocess.run(["lean", out_path], capture_output=True, text=True, timeout=120)
        ok = proc.returncode == 0 and not proc.stdout.strip() and not proc.stderr.strip()
        return {"status": "proven" if ok else "failed", "returncode": proc.returncode,
                "stdout": proc.stdout.strip(), "stderr": proc.stderr.strip(),
                "proof_file": os.path.abspath(out_path)}
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "proof_file": os.path.abspath(out_path)}


def main():
    parser = argparse.ArgumentParser(description="Check a Lean 4 proof when Lean is installed.")
    parser.add_argument("--proof-file", help="Path to a .lean file with the proof")
    parser.add_argument("--proof", help="Inline Lean 4 source (used if no file given)")
    parser.add_argument("--out", default="proof.lean", help="Where to write the .lean file")
    args = parser.parse_args()

    if args.proof_file:
        with open(args.proof_file, encoding="utf-8") as fh:
            source = fh.read()
    elif args.proof:
        source = args.proof
    else:
        print("error: provide --proof-file or --proof", file=sys.stderr)
        return 2

    result = run_proof(source, args.out)
    result["engine"] = "lean4" if lean_available() else "unavailable"
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "proven" else (2 if result["status"] == "not-executed" else 1)


if __name__ == "__main__":
    sys.exit(main())
