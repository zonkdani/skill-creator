#!/usr/bin/env python3
"""Classify an error message into a category with root-cause hypotheses.

Stdlib only. Never makes network calls and never touches credentials.
"""

import argparse
import hashlib
import json
import re
import sys

CATEGORIES = [
    {
        "id": "rate_limit",
        "patterns": [r"rate[\s_-]?limit", r"\b429\b", r"too many requests", r"quota exceeded", r"resource exhausted", r"throttl"],
        "retryable": True,
        "root_causes": [
            "API rate limit or quota exhausted for the current key/plan",
            "Too many parallel requests from this agent or workspace",
        ],
        "strategies": ["backoff_retry", "serialize_requests", "reduce_payload"],
    },
    {
        "id": "timeout",
        "patterns": [r"timed?\s*out", r"\btimeout\b", r"ETIMEDOUT", r"deadline exceeded", r"408\b"],
        "retryable": True,
        "root_causes": [
            "Request exceeded the client or server time limit",
            "Slow network path or overloaded upstream service",
        ],
        "strategies": ["backoff_retry", "increase_timeout", "smaller_request"],
    },
    {
        "id": "network_error",
        "patterns": [r"connection refused", r"ECONNREFUSED", r"ECONNRESET", r"ENOTFOUND", r"EAI_AGAIN", r"no such host", r"network is unreachable", r"connection reset", r"SSL certificate", r"CERT", r"handshake"],
        "retryable": True,
        "root_causes": [
            "DNS resolution failure or offline network",
            "Upstream service down or refusing connections",
            "TLS/certificate problem on the network path",
        ],
        "strategies": ["backoff_retry", "check_connectivity", "alternative_endpoint"],
    },
    {
        "id": "permission_error",
        "patterns": [r"permission denied", r"EACCES", r"EPERM", r"operation not permitted", r"access denied", r"forbidden"],
        "retryable": False,
        "root_causes": [
            "Insufficient file or API permissions",
            "The agent is not authorized for this resource",
        ],
        "strategies": ["request_approval", "use_alternative_resource"],
    },
    {
        "id": "dependency_error",
        "patterns": [r"ModuleNotFoundError", r"ImportError", r"No module named", r"command not found", r"not recognized as", r"missing dependency", r"package .* not found", r"cannot find module"],
        "retryable": False,
        "root_causes": [
            "A required Python module is not installed",
            "A required CLI tool is missing from PATH",
            "Dependency version conflict",
        ],
        "strategies": ["install_dependency_with_approval", "find_alternative_tool", "stdlib_fallback"],
    },
    {
        "id": "config_error",
        "patterns": [r"config", r"configuration", r"KeyError", r"missing key", r"invalid (yaml|yml|json|toml|ini)", r"JSONDecodeError", r"YAMLError", r"expected .* got", r"environment variable .* (is )?(not set|missing|undefined)", r"unset"],
        "retryable": False,
        "root_causes": [
            "Malformed configuration file (syntax error)",
            "Required configuration key or environment variable missing",
            "Configuration value has the wrong type or format",
        ],
        "strategies": ["fix_config_syntax", "supply_missing_value", "load_defaults"],
    },
    {
        "id": "api_error",
        "patterns": [r"\b401\b", r"\b403\b", r"\b400\b", r"\b404\b", r"\b500\b", r"\b502\b", r"\b503\b", r"\b504\b", r"invalid api key", r"authentication", r"unauthorized", r"bad request", r"invalid_request", r"server error"],
        "retryable": False,
        "root_causes": [
            "Invalid, expired, or missing API credential",
            "Request payload malformed or missing required fields",
            "Upstream service error (5xx)",
        ],
        "strategies": ["fix_request_payload", "check_credentials_presence", "backoff_retry_5xx", "alternative_model_or_endpoint"],
    },
    {
        "id": "script_error",
        "patterns": [r"SyntaxError", r"Traceback", r"NameError", r"TypeError", r"AttributeError", r"ValueError", r"exit code", r"non-zero exit", r"returned [1-9]", r"Exception"],
        "retryable": False,
        "root_causes": [
            "Bug in the script (exception or non-zero exit)",
            "Unexpected input or environment the script did not handle",
        ],
        "strategies": ["read_traceback_and_fix", "add_input_validation", "rollback_and_retry"],
    },
]

FALLBACK = {
    "id": "unknown",
    "patterns": [],
    "retryable": False,
    "root_causes": ["Unrecognized failure; collect more error output"],
    "strategies": ["collect_more_context", "consult_knowledge_base", "ask_user"],
}

_NORMALIZE_PATTERNS = [
    (re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I), "<uuid>"),
    (re.compile(r"\b[0-9a-f]{16,}\b", re.I), "<hex>"),
    (re.compile(r"\d+"), "<n>"),
    (re.compile(r"[\w./-]+\.(py|json|yaml|yml|toml|ini|txt|md|log|sh)\b"), "<file>"),
    (re.compile(r"\s+"), " "),
]


def normalize_signature(text, max_len=200):
    """Reduce an error message to a stable signature for knowledge lookup."""
    lowered = (text or "").lower()
    for rx, repl in _NORMALIZE_PATTERNS:
        lowered = rx.sub(repl, lowered)
    return lowered.strip()[:max_len]


def signature_for(category_id, text):
    digest = hashlib.sha1(normalize_signature(text).encode("utf-8")).hexdigest()[:10]
    return f"{category_id}:{digest}"


def diagnose(text):
    """Return a structured diagnosis dict for the given error text."""
    text = text or ""
    best = None
    best_score = 0
    for cat in CATEGORIES:
        score = sum(1 for p in cat["patterns"] if re.search(p, text, re.I))
        if score > best_score:
            best = cat
            best_score = score
    chosen = best if best else FALLBACK
    confidence = "high" if best_score >= 2 else ("medium" if best_score == 1 else "low")
    return {
        "category": chosen["id"],
        "confidence": confidence,
        "matched_patterns": best_score,
        "retryable": chosen["retryable"],
        "root_causes": list(chosen["root_causes"]),
        "strategies": list(chosen["strategies"]),
        "signature": signature_for(chosen["id"], text),
        "normalized": normalize_signature(text),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Classify an error and propose root causes.")
    parser.add_argument("--text", help="Error text to classify (or pass via stdin)")
    parser.add_argument("--json", action="store_true", help="Emit JSON (default when piped)")
    args = parser.parse_args(argv)

    text = args.text if args.text is not None else sys.stdin.read()
    if not text.strip():
        print("error: no error text provided", file=sys.stderr)
        return 2
    result = diagnose(text)
    if args.json or not sys.stdout.isatty():
        print(json.dumps(result, indent=2))
    else:
        print(f"category:    {result['category']} (confidence: {result['confidence']})")
        print(f"retryable:   {result['retryable']}")
        print(f"signature:   {result['signature']}")
        print("root causes:")
        for cause in result["root_causes"]:
            print(f"  - {cause}")
        print("strategies:  " + ", ".join(result["strategies"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
