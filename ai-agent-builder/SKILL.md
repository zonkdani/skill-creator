---
name: |
  ai-agent-builder
description: |
  Load this skill when the user wants to design, prototype, or build their own personal AI agent inspired by Meta's Muse (agentic AI that takes actions on the user's behalf across apps and the web), including architecture, tool use, permissions, sandboxing, and safety design.
---

# AI Agent Builder (Muse-style)

Guide for building a personal AI agent that can take real actions, not just chat. Inspired by Meta's Muse: a cloud VM with a browser, a permission system, and human-in-the-loop oversight.

## Core architecture

1. **Planner / loop.** ReAct or plan-then-execute loop: observe → reason → act → observe. Never a single-turn answer when a task needs multiple steps.
2. **Model.** Pick an LLM with strong tool-use/function-calling (e.g. Llama API, or another provider). Keep model calls behind an interface so the model can be swapped.
3. **Tools.** Expose capabilities as typed tools: web search, browser actions, HTTP/API calls to connected services, file ops, email/calendar, shell (sandboxed). Every tool declares required permission scope (read vs write).
4. **Sandbox.** Run agent actions in an isolated environment (container/VM with its own browser and credentials vault). Never run agent actions on the user's host machine with full privileges.
5. **Memory.** Short-term (conversation/task state) + long-term (user preferences, facts, past tasks) in a vector store. Summarize aggressively to control context cost.
6. **Permissions (Sentinel-style).** Tiered consent per tool and per site: ask once / always allow / deny, with a default policy per connection. Always confirm before irreversible or financial actions (purchases, sending messages, deleting data).
7. **Oversight UI.** Show a live view of what the agent is doing (steps, browser view, audit log of actions taken and planned). User must be able to intervene or stop at any point.

## Safety rules

- Credentials live only in the secure vault; the model never sees raw passwords or payment data.
- Agent must identify itself when interacting with third-party sites; respect robots.txt and site terms; expect blocks (e.g. retailers blocking agent traffic).
- Rate-limit actions; add circuit breakers for loops or repeated failures.
- Log every action with justification for auditability.

## Suggested build order

1. Chat + single tool (web search) → 2. Tool-use loop with 3-5 tools → 3. Sandboxed browser automation → 4. Permission system + approval flow → 5. Memory + background/scheduled tasks → 6. Audit UI and evaluation suite.

## Engineering practices

- Typed tool schemas, strict output parsing, retries with backoff on tool errors.
- Eval harness: scripted tasks with success criteria before shipping changes.
- Never hardcode secrets; use env/vault. Keep prompts and tool descriptions versioned.
- Ship behind a feature flag; start with a small trusted-user beta.
