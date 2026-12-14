#!/usr/bin/env python3
"""Automatic discovery of installed skills, bundled scripts, CLI tools, and MCP integrations.

Only inspects what actually exists on the host: skill directories containing
SKILL.md, executable files on PATH (allowlisted), and MCP config files that are
present. Nothing is invented or assumed.
"""

import json
import os
import re
import stat
import time

from registry import empty_registry, upsert_capability

SKILL_KEYWORD_MAP = {
    "skill-creator": ("skill-mgmt", ["create", "skill", "validate", "audit", "package", "build"]),
    "tool-builder": ("skill-mgmt", ["tool", "builder", "integration", "mcp"]),
    "self-healing": ("reliability", ["retry", "heal", "recover", "fallback", "resilience"]),
    "captcha-handler": ("web", ["captcha", "bot", "challenge", "web"]),
    "bug-bounty-researcher": ("research", ["bug bounty", "vulnerability", "security research", "recon"]),
    "network-diagnostics": ("network", ["network", "dns", "ping", "latency", "connectivity", "diagnos"]),
    "web-reliability": ("web", ["web", "http", "uptime", "scrape", "reliability"]),
}

DEFAULT_CLI_ALLOWLIST = [
    "git", "python3", "node", "jq", "zip", "unzip", "curl", "gh", "grep", "cat", "echo",
]


def parse_skill_frontmatter(path):
    """Minimal YAML-frontmatter reader for SKILL.md (name, description, metadata)."""
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if not text.startswith("---"):
        return {}
    lines = text.splitlines()
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        return {}
    fields = {}
    current = None
    for raw in lines[1:end]:
        if not raw.strip():
            continue
        if raw[0] in (" ", "\t") and current:
            continue
        if ":" in raw:
            key, _, value = raw.partition(":")
            key = key.strip()
            value = value.strip()
            if value in ("", ">-", "|", ">", "|-"):
                fields[key] = ""
                current = key
            else:
                fields[key] = value.strip('"').strip("'")
                current = None
    if fields.get("description") == "":
        collected = []
        active = False
        for raw in lines[1:end]:
            if raw.startswith("description:"):
                active = True
                continue
            if active:
                if raw and not raw[0].isspace():
                    active = False
                elif raw.strip():
                    collected.append(raw.strip())
        fields["description"] = " ".join(collected)
    return fields


def _keywords_for(name, description):
    keywords = set()
    entry = SKILL_KEYWORD_MAP.get(name)
    if entry:
        keywords.update(entry[1])
    for token in re.findall(r"[a-z][a-z0-9-]{2,}", (description or "").lower()):
        keywords.add(token)
    return sorted(keywords)[:40]


def _category_for(name, description):
    entry = SKILL_KEYWORD_MAP.get(name)
    if entry:
        return entry[0]
    desc = (description or "").lower()
    if any(w in desc for w in ("research", "security", "bug bounty")):
        return "research"
    if any(w in desc for w in ("web", "http", "scrape", "captcha")):
        return "web"
    if any(w in desc for w in ("network", "diagnos")):
        return "network"
    if any(w in desc for w in ("skill", "tool", "build", "create")):
        return "skill-mgmt"
    return "general"


def discover_skills(roots):
    """Scan skill roots for directories containing SKILL.md; return capability entries."""
    caps = []
    seen = set()
    for root in roots:
        root = os.path.expanduser(root)
        if not os.path.isdir(root):
            continue
        for entry in sorted(os.listdir(root)):
            skill_dir = os.path.join(root, entry)
            skill_md = os.path.join(skill_dir, "SKILL.md")
            if not os.path.isdir(skill_dir) or not os.path.isfile(skill_md):
                continue
            real = os.path.realpath(skill_dir)
            if real in seen:
                continue
            seen.add(real)
            fm = parse_skill_frontmatter(skill_md)
            name = fm.get("name") or entry
            desc = fm.get("description") or ""
            cap = {
                "id": f"skill:{name}",
                "kind": "skill",
                "name": name,
                "description": desc[:500],
                "keywords": _keywords_for(name, desc),
                "categories": [_category_for(name, desc)],
                "path": skill_dir,
                "permissions": ["fs.read"],
                "cost": {"tokens": 2000},
                "metadata": {"source": "skills-dir"},
            }
            caps.append(cap)
            scripts_dir = os.path.join(skill_dir, "scripts")
            if os.path.isdir(scripts_dir):
                for fname in sorted(os.listdir(scripts_dir)):
                    if fname.endswith(".py"):
                        caps.append(
                            {
                                "id": f"script:{name}/{fname}",
                                "kind": "script",
                                "name": f"{name}/{fname}",
                                "description": f"Bundled script of skill '{name}': {fname}",
                                "keywords": [name, fname.replace(".py", "").replace("_", "-")],
                                "categories": [cap["categories"][0]],
                                "path": os.path.join(scripts_dir, fname),
                                "permissions": ["fs.read", "exec"],
                                "cost": {"tokens": 500},
                                "metadata": {"skill": name},
                            }
                        )
    return caps


def discover_cli_tools(path_dirs=None, allowlist=None):
    """Record allowlisted executables present on PATH. Never executes them."""
    allowlist = allowlist or DEFAULT_CLI_ALLOWLIST
    path_dirs = path_dirs or os.environ.get("PATH", "").split(os.pathsep)
    caps = []
    seen = set()
    for directory in path_dirs:
        if not directory or not os.path.isdir(directory):
            continue
        for name in allowlist:
            if name in seen:
                continue
            full = os.path.join(directory, name)
            if os.path.isfile(full) and os.access(full, os.X_OK):
                mode = os.stat(full).st_mode
                if not (mode & stat.S_IXUSR):
                    continue
                seen.add(name)
                caps.append(
                    {
                        "id": f"cli:{name}",
                        "kind": "cli",
                        "name": name,
                        "description": f"Command-line tool '{name}' available at {full}",
                        "keywords": [name],
                        "categories": ["cli"],
                        "path": full,
                        "permissions": ["exec"],
                        "cost": {"tokens": 100},
                        "metadata": {"source": "PATH"},
                    }
                )
    return caps


def discover_mcp(config_paths):
    """Read MCP config files that actually exist; extract server/tool names."""
    caps = []
    seen = set()
    for cfg in config_paths:
        cfg = os.path.expanduser(cfg)
        if not os.path.isfile(cfg):
            continue
        try:
            with open(cfg, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            continue
        servers = {}
        if isinstance(data, dict):
            servers = data.get("mcpServers") or data.get("servers") or {}
        elif isinstance(data, list):
            servers = {str(i): item for i, item in enumerate(data)}
        for server_name, spec in servers.items():
            if not isinstance(spec, dict):
                continue
            sid = f"mcp:{server_name}"
            if sid in seen:
                continue
            seen.add(sid)
            tools = spec.get("tools") or []
            tool_names = [t.get("name") if isinstance(t, dict) else str(t) for t in tools]
            desc = f"MCP server '{server_name}'"
            if tool_names:
                desc += " exposing tools: " + ", ".join(tool_names[:10])
            caps.append(
                {
                    "id": sid,
                    "kind": "mcp",
                    "name": f"mcp:{server_name}",
                    "description": desc,
                    "keywords": [server_name] + [t for t in tool_names if t],
                    "categories": ["mcp"],
                    "path": cfg,
                    "permissions": ["mcp.call"],
                    "cost": {"tokens": 800},
                    "metadata": {"server": server_name, "tools": tool_names},
                }
            )
    return caps


def default_config():
    """Default discovery configuration; overridable via dts.config JSON.

    Every key in the shipped example config must be listed here: load_config
    only copies keys present in this dict, so a missing key would silently
    drop the user's setting (state_dir, weights, token_budget, max_parallel,
    policy_path were previously lost this way).
    """
    return {
        "state_dir": "~/.muse/dynamic-tool-selection",
        "skills_dirs": [
            os.environ.get("MUSE_SKILLS_DIR", ""),
            "~/.muse/skills",
            "~/.config/muse/skills",
            "./skills",
        ],
        "path_dirs": [],
        "cli_allowlist": DEFAULT_CLI_ALLOWLIST,
        "mcp_config_paths": [
            os.environ.get("MUSE_MCP_CONFIG", ""),
            "~/.muse/mcp.json",
            "~/.muse/config.json",
            "~/.config/muse/mcp.json",
            "./mcp.json",
        ],
        "weights": None,
        "token_budget": None,
        "max_parallel": 4,
        "policy_path": None,
    }


def load_config(path=None):
    cfg = default_config()
    if path and os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        for key in cfg:
            if key in data:
                cfg[key] = data[key]
    cfg["skills_dirs"] = [d for d in cfg["skills_dirs"] if d]
    cfg["mcp_config_paths"] = [p for p in cfg["mcp_config_paths"] if p]
    return cfg


def discover_all(config=None, registry_path=None):
    """Run full discovery and merge results into a registry document."""
    config = config or load_config()
    reg = empty_registry()
    reg["generated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    for cap in discover_skills(config.get("skills_dirs", [])):
        upsert_capability(reg, cap)
    for cap in discover_cli_tools(path_dirs=config.get("path_dirs") or None, allowlist=config.get("cli_allowlist")):
        upsert_capability(reg, cap)
    for cap in discover_mcp(config.get("mcp_config_paths", [])):
        upsert_capability(reg, cap)
    if registry_path:
        from registry import save_registry

        save_registry(registry_path, reg)
    return reg


def refresh_new_skills(reg, config=None):
    """Detect newly installed skills since the registry was generated; add them.

    Returns the list of newly discovered capability ids.
    """
    config = config or load_config()
    existing = {c["id"] for c in reg.get("capabilities", [])}
    fresh = discover_skills(config.get("skills_dirs", []))
    added = []
    for cap in fresh:
        if cap["id"] not in existing:
            upsert_capability(reg, cap)
            added.append(cap["id"])
    return added
