# Capability model and registry schema

A **capability** is anything the host can do: an installed skill, a bundled
script, a CLI tool on PATH, or an MCP server tool.

```json
{
  "id": "skill:web-reliability",
  "kind": "skill | script | cli | mcp",
  "name": "web-reliability",
  "description": "what it does, from its SKILL.md frontmatter",
  "keywords": ["web", "uptime", "reliability"],
  "categories": ["web"],
  "path": "/abs/path/to/skill-dir or executable or mcp config",
  "permissions": ["fs.read", "exec", "mcp.call"],
  "cost": {"tokens": 2000},
  "metadata": {"source": "skills-dir | PATH | mcp-config"}
}
```

Registry document (see `assets/schemas/registry.schema.json`):

```json
{
  "schema_version": 1,
  "generated_at": "2025-01-01T00:00:00Z",
  "capabilities": [ ... ]
}
```

## Discovery rules

- **Skills**: every directory under a skills root containing `SKILL.md`.
  Name/description come from the frontmatter; keywords are derived from the
  description plus a built-in map for known skills (see
  `references/skill-integration.md`). Bundled `scripts/*.py` become `script:`
  capabilities.
- **CLI tools**: only names in `cli_allowlist` that exist as executable files
  on `PATH`. Presence is recorded; tools are never executed during discovery.
- **MCP**: only config files that exist (`MUSE_MCP_CONFIG`, `~/.muse/mcp.json`,
  `./mcp.json`, ...). Supports `{"mcpServers": {...}}`, `{"servers": {...}}`,
  and list shapes. Missing files yield no entries — nothing is invented.

## Ranking score

```
score = w.capability * match(task, cap)          # keyword/category overlap, [0,1]
      + w.reliability * smoothed_success_rate    # (successes+1)/(calls+2)
      + w.latency    * 1/(1 + avg_latency_s)
      + w.cost       * 1/(1 + tokens/1000)
```

Default weights: capability 0.5, reliability 0.2, latency 0.15, cost 0.15.
Configurable via `weights` in the dts config. Tools denied by policy or over
the token budget are removed before ranking.
