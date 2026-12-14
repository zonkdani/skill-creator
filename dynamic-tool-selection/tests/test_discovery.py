#!/usr/bin/env python3
"""Tests for automatic discovery of skills, scripts, CLI tools, MCP integrations."""

import json
import os

from helpers import TempDirCase, make_executable, make_skill, write_json

import discovery
from registry import empty_registry, upsert_capability


class TestDiscovery(TempDirCase, __import__("unittest").TestCase):
    def test_discovers_skill_with_frontmatter(self):
        skills = os.path.join(self.dir, "skills")
        os.makedirs(skills)
        make_skill(skills, "web-reliability", "Scrape websites and check uptime reliability")
        caps = discovery.discover_skills([skills])
        skill_caps = [c for c in caps if c["kind"] == "skill"]
        self.assertEqual(len(skill_caps), 1)
        self.assertEqual(skill_caps[0]["id"], "skill:web-reliability")
        self.assertEqual(skill_caps[0]["categories"], ["web"])
        self.assertIn("uptime", skill_caps[0]["keywords"])

    def test_discovers_bundled_scripts(self):
        skills = os.path.join(self.dir, "skills")
        os.makedirs(skills)
        make_skill(skills, "my-skill", "does things")
        caps = discovery.discover_skills([skills])
        script_caps = [c for c in caps if c["kind"] == "script"]
        self.assertEqual(len(script_caps), 1)
        self.assertEqual(script_caps[0]["id"], "script:my-skill/helper.py")

    def test_ignores_dirs_without_skill_md(self):
        skills = os.path.join(self.dir, "skills")
        os.makedirs(os.path.join(skills, "not-a-skill"))
        self.assertEqual(discovery.discover_skills([skills]), [])

    def test_discovers_cli_tools_on_path(self):
        bin_dir = os.path.join(self.dir, "bin")
        os.makedirs(bin_dir)
        make_executable(bin_dir, "faketool", "echo hi")
        caps = discovery.discover_cli_tools([bin_dir], allowlist=["faketool", "missing-tool"])
        self.assertEqual([c["name"] for c in caps], ["faketool"])
        self.assertEqual(caps[0]["kind"], "cli")

    def test_ignores_non_executable_files(self):
        bin_dir = os.path.join(self.dir, "bin")
        os.makedirs(bin_dir)
        path = os.path.join(bin_dir, "faketool")
        with open(path, "w") as fh:
            fh.write("not executable")
        caps = discovery.discover_cli_tools([bin_dir], allowlist=["faketool"])
        self.assertEqual(caps, [])

    def test_discovers_mcp_config_when_present(self):
        cfg = write_json(
            os.path.join(self.dir, "mcp.json"),
            {"mcpServers": {"fs": {"command": "npx", "tools": [{"name": "read_file"}, {"name": "write_file"}]}}},
        )
        caps = discovery.discover_mcp([cfg, os.path.join(self.dir, "missing.json")])
        self.assertEqual(len(caps), 1)
        self.assertEqual(caps[0]["id"], "mcp:fs")
        self.assertEqual(caps[0]["metadata"]["tools"], ["read_file", "write_file"])

    def test_mcp_missing_files_yield_nothing(self):
        caps = discovery.discover_mcp([os.path.join(self.dir, "nope.json")])
        self.assertEqual(caps, [])

    def test_discover_all_merges_kinds(self):
        skills = os.path.join(self.dir, "skills")
        bin_dir = os.path.join(self.dir, "bin")
        os.makedirs(skills)
        os.makedirs(bin_dir)
        make_skill(skills, "web-reliability", "web uptime checks")
        make_executable(bin_dir, "faketool", "echo hi")
        cfg = {"skills_dirs": [skills], "path_dirs": [bin_dir], "cli_allowlist": ["faketool"], "mcp_config_paths": []}
        reg = discovery.discover_all(cfg)
        kinds = {c["kind"] for c in reg["capabilities"]}
        self.assertIn("skill", kinds)
        self.assertIn("script", kinds)
        self.assertIn("cli", kinds)

    def test_refresh_detects_newly_installed_skill(self):
        skills = os.path.join(self.dir, "skills")
        os.makedirs(skills)
        make_skill(skills, "skill-a", "first skill")
        cfg = {"skills_dirs": [skills]}
        reg = empty_registry()
        for cap in discovery.discover_skills([skills]):
            upsert_capability(reg, cap)
        self.assertEqual(discovery.refresh_new_skills(reg, cfg), [])
        make_skill(skills, "skill-b", "newly installed skill")
        added = discovery.refresh_new_skills(reg, cfg)
        self.assertEqual(set(added), {"skill:skill-b", "script:skill-b/helper.py"})
        self.assertEqual(len(reg["capabilities"]), 4)  # skill-a + script, skill-b + script

    def test_load_config_preserves_extra_keys(self):
        cfg_path = write_json(os.path.join(self.dir, "cfg.json"), {
            "state_dir": "/tmp/dts-state",
            "skills_dirs": ["/tmp/skills"],
            "weights": {"capability": 0.9},
            "token_budget": 1234,
            "max_parallel": 2,
            "policy_path": "/tmp/policy.json",
        })
        cfg = discovery.load_config(cfg_path)
        self.assertEqual(cfg["state_dir"], "/tmp/dts-state")
        self.assertEqual(cfg["weights"], {"capability": 0.9})
        self.assertEqual(cfg["token_budget"], 1234)
        self.assertEqual(cfg["max_parallel"], 2)
        self.assertEqual(cfg["policy_path"], "/tmp/policy.json")
