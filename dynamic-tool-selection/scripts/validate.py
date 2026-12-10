#!/usr/bin/env python3
"""Result validation and false-success detection.

A step is considered failed when the exit code is non-zero, when the output
violates the step's expectations, or when the output contains error markers
even though the exit code was 0 (false success).
"""

import json

ERROR_MARKERS = [
    "Traceback (most recent call last)",
    "command not found",
    "Permission denied",
    "No such file or directory",
    "syntax error near unexpected token",
    "ERROR:",
    "FATAL:",
    "panic:",
    "exception:",
]


def detect_false_success(output):
    """Return a list of error markers found in output despite exit code 0."""
    if not output:
        return []
    return [m for m in ERROR_MARKERS if m in output]


def validate_output(step, output, exit_code):
    """Validate a step result. Returns (ok, reasons)."""
    reasons = []
    if exit_code != 0:
        reasons.append(f"exit code {exit_code}")
    expect = step.get("expect") or {}
    if isinstance(output, bytes):
        output = output.decode("utf-8", "replace")
    output = output or ""
    if expect.get("min_bytes") is not None and len(output.encode("utf-8")) < expect["min_bytes"]:
        reasons.append(f"output too small: {len(output.encode('utf-8'))} bytes < {expect['min_bytes']}")
    if expect.get("contains") and expect["contains"] not in output:
        reasons.append(f"output missing expected content {expect['contains']!r}")
    if expect.get("not_contains") and expect["not_contains"] in output:
        reasons.append(f"output contains forbidden content {expect['not_contains']!r}")
    if expect.get("json"):
        try:
            json.loads(output)
        except ValueError as exc:
            reasons.append(f"output is not valid JSON: {exc}")
    if expect.get("nonempty") and not output.strip():
        reasons.append("output is empty")
    if exit_code == 0:
        for marker in detect_false_success(output):
            reasons.append(f"false success: output contains error marker {marker!r}")
    return (len(reasons) == 0), reasons
