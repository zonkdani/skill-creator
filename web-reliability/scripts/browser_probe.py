#!/usr/bin/env python3
"""Detect browser automation capabilities available on the host.

Read-only environment inspection: reports Python version and whether common
browsers (chromium, chrome, firefox) and automation libraries (playwright,
selenium) or node are present. Makes no network requests. Standard library
only.
"""

import importlib.util
import json
import platform
import shutil
import sys

BROWSERS = ["chromium", "chromium-browser", "google-chrome", "chrome", "firefox", "node"]
LIBS = ["playwright", "selenium"]


def main():
    out = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "browsers": {b: shutil.which(b) for b in BROWSERS if shutil.which(b)},
        "automation_libs": {lib: importlib.util.find_spec(lib) is not None for lib in LIBS},
    }
    out["headless_rendering_available"] = (
        out["automation_libs"]["playwright"] or out["automation_libs"]["selenium"]
    ) and bool(out["browsers"])
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
