#!/usr/bin/env python3
"""Task classification: map free-text task descriptions to capability categories."""

import re

CATEGORY_KEYWORDS = {
    "research": ["research", "find", "search", "look up", "investigate", "bug bounty",
                 "vulnerability", "recon", "analyze", "report"],
    "web": ["web", "http", "https", "scrape", "crawl", "website", "url", "captcha",
            "uptime", "reliability", "fetch page"],
    "network": ["network", "dns", "ping", "latency", "connectivity", "diagnos", "tcp", "port"],
    "file": ["file", "files", "read", "write", "edit", "directory", "folder", "path", "rename"],
    "code": ["code", "function", "script", "refactor", "test", "debug", "fix bug", "implement",
             "python", "javascript", "typescript", "build"],
    "git": ["git", "commit", "branch", "merge", "pull request", "pr", "repo", "push", "clone"],
    "data": ["json", "csv", "yaml", "parse", "transform", "data", "jq", "table", "extract"],
    "skill-mgmt": ["skill", "install", "create", "validate", "audit", "package", "tool-builder",
                   "mcp", "integration"],
    "reliability": ["retry", "fallback", "resilience", "heal", "recover", "flaky", "self-healing"],
    "creative": ["write", "draft", "summarize", "document", "readme", "docs"],
}


def tokenize(text):
    return [t for t in re.findall(r"[a-z][a-z0-9-]{1,}", (text or "").lower()) if len(t) > 1]


def classify(task_text, top_k=3):
    """Return [(category, score)] sorted by descending score.

    Score = number of distinct matching keywords (longer phrases weighted double).
    """
    text = (task_text or "").lower()
    tokens = set(tokenize(task_text))
    scores = {}
    for category, keywords in CATEGORY_KEYWORDS.items():
        score = 0
        for kw in keywords:
            if " " in kw:
                if kw in text:
                    score += 2
            elif kw in tokens:
                score += 1
        if score > 0:
            scores[category] = score
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    return ranked[:top_k] if top_k else ranked


def required_capabilities(task_text):
    """Categories the task appears to need, as an ordered list."""
    return [cat for cat, _ in classify(task_text, top_k=5)]
