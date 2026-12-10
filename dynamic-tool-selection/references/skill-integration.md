# Integrating with existing skills

The engine discovers any of these skills automatically when they are installed
(their directory with `SKILL.md` is under a skills root). It maps them to
categories and keywords so classification and ranking route tasks to them:

| Skill | Category | Trigger keywords | How dynamic-tool-selection uses it |
| --- | --- | --- | --- |
| `skill-creator` | skill-mgmt | create, skill, validate, audit, package, build | Chained first when the task is "build/create a skill": discovery → plan → the host runs `skill:skill-creator` (deferred step) → results validated |
| `tool-builder` | skill-mgmt | tool, builder, integration, mcp | Selected for "add a tool/integration"; MCP capabilities it registers appear after the next `discover --refresh` |
| `self-healing` | reliability | retry, heal, recover, fallback, resilience | Selected when a previous run failed; the engine's own fallback mirrors its retry strategy |
| `captcha-handler` | web | captcha, bot, challenge | Selected for web tasks blocked by captchas |
| `bug-bounty-researcher` | research | bug bounty, vulnerability, recon, security research | Selected first for security research tasks, chained before report-writing steps |
| `network-diagnostics` | network | network, dns, ping, latency, connectivity | Selected for connectivity/latency investigation; its findings feed reliability metrics |
| `web-reliability` | web | web, http, uptime, scrape, reliability | Selected for scraping/monitoring; pairs with captcha-handler via dependency edges |

## Chaining pattern

A multi-skill task becomes a pipeline, e.g.:

```json
{
  "name": "bounty-report",
  "steps": [
    {"id": "research", "tool": "skill:bug-bounty-researcher", "depends_on": []},
    {"id": "diagnose", "tool": "skill:network-diagnostics", "depends_on": ["research"]},
    {"id": "report", "tool": "skill:skill-creator", "args": ["write-report"], "depends_on": ["diagnose"]}
  ]
}
```

`skill:` steps are deferred to the host agent with an instruction payload;
their outputs are checkpointed so `--resume` continues the chain.

## New skills

Run `python3 scripts/dts.py discover --refresh` after installing anything new.
Only newly seen capability ids are added; existing entries are preserved.
