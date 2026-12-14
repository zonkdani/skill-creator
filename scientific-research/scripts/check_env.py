#!/usr/bin/env python3
"""Detect the host research environment: Python version and optional engines.

Reports which computational backends are usable so the agent can pick the
strongest available engine and degrade gracefully when one is missing.
Stdlib only; never fabricates availability.
"""

import argparse
import json
import shutil
import platform
import sys

OPTIONAL_MODULES = ["sympy", "numpy", "scipy", "z3"]
OPTIONAL_BINARIES = ["lean", "lake", "jupyter", "elan"]


def module_version(name):
    try:
        mod = __import__(name)
        return getattr(mod, "__version__", "present")
    except Exception:
        return None


def detect():
    report = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "modules": {m: module_version(m) for m in OPTIONAL_MODULES},
        "binaries": {b: shutil.which(b) for b in OPTIONAL_BINARIES},
    }
    report["engines"] = {
        "sympy": report["modules"]["sympy"] is not None,
        "numpy": report["modules"]["numpy"] is not None,
        "scipy": report["modules"]["scipy"] is not None,
        "z3": report["modules"]["z3"] is not None,
        "lean4": report["binaries"]["lean"] is not None,
        "jupyter": report["binaries"]["jupyter"] is not None,
    }
    report["core"] = "pure-python (stdlib) always available"
    return report


def main():
    parser = argparse.ArgumentParser(description="Detect available research engines.")
    parser.add_argument("--json", action="store_true", help="Emit JSON (default).")
    args = parser.parse_args()
    print(json.dumps(detect(), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
