#!/usr/bin/env python3
"""Workflow planning: DAG construction, cycle detection, parallel levels, auto-planning."""

from classify import required_capabilities
from registry import find_capabilities

MAX_AUTO_STEPS = 8


class PlanError(Exception):
    """Raised for invalid workflows: unknown deps, cycles, bad fields."""


def validate_workflow(wf):
    """Structural validation of a workflow document. Returns a list of errors."""
    errors = []
    if not isinstance(wf, dict):
        return ["workflow: root must be an object"]
    steps = wf.get("steps")
    if not isinstance(steps, list) or not steps:
        return ["workflow: 'steps' must be a non-empty list"]
    ids = set()
    for i, step in enumerate(steps):
        if not isinstance(step, dict):
            errors.append(f"steps[{i}]: must be an object")
            continue
        sid = step.get("id")
        if not sid or not isinstance(sid, str):
            errors.append(f"steps[{i}]: 'id' is required")
            continue
        if sid in ids:
            errors.append(f"steps[{i}]: duplicate id '{sid}'")
        ids.add(sid)
        if not step.get("tool") and not step.get("command"):
            errors.append(f"steps[{i}] ({sid}): needs 'tool' or 'command'")
        deps = step.get("depends_on", [])
        if not isinstance(deps, list):
            errors.append(f"steps[{i}] ({sid}): 'depends_on' must be a list")
    known = ids
    for i, step in enumerate(steps):
        if not isinstance(step, dict):
            continue
        for dep in step.get("depends_on", []) or []:
            if dep not in known:
                errors.append(f"steps[{i}] ({step.get('id')}): unknown dependency '{dep}'")
    if not errors:
        try:
            detect_cycles(steps)
        except PlanError as exc:
            errors.append(str(exc))
    return errors


def detect_cycles(steps):
    """Raise PlanError if the dependency graph contains a cycle."""
    graph = {s["id"]: list(s.get("depends_on", []) or []) for s in steps if isinstance(s, dict) and s.get("id")}
    WHITE, GRAY, BLACK = 0, 1, 2
    color = {node: WHITE for node in graph}
    stack = []

    def visit(node):
        color[node] = GRAY
        stack.append(node)
        for dep in graph.get(node, []):
            if color.get(dep) == GRAY:
                cycle = stack[stack.index(dep):] + [dep]
                raise PlanError("circular dependency detected: " + " -> ".join(cycle))
            if color.get(dep) == WHITE and dep in graph:
                visit(dep)
        stack.pop()
        color[node] = BLACK

    for node in graph:
        if color[node] == WHITE:
            visit(node)
    return False


def topo_levels(steps):
    """Kahn's algorithm by levels: level 0 has no deps, each next level depends
    only on earlier levels. Steps within a level can run in parallel."""
    detect_cycles(steps)
    by_id = {s["id"]: s for s in steps}
    remaining = {sid: set(s.get("depends_on", []) or []) for sid, s in by_id.items()}
    levels = []
    done = set()
    while remaining:
        ready = sorted(sid for sid, deps in remaining.items() if deps <= done)
        if not ready:
            raise PlanError("circular dependency detected: " + ", ".join(sorted(remaining)))
        levels.append(ready)
        for sid in ready:
            done.add(sid)
            del remaining[sid]
    return levels


def plan_workflow(task_text, registry, metrics=None, policy=None, max_steps=MAX_AUTO_STEPS):
    """Auto-plan a workflow for a free-text task.

    Classifies the task, picks the best allowed capability per required
    category, and chains them as a sequential pipeline (each step depends on
    the previous) — a safe default that also resolves multi-skill chaining.
    """
    from selector import select_tool

    categories = required_capabilities(task_text)
    if not categories:
        categories = ["general"]
    steps = []
    prev = None
    used = set()
    for category in categories:
        caps = find_capabilities(registry, categories=[category])
        if not caps:
            caps = find_capabilities(registry, keywords=[category])
        if not caps:
            continue
        sel = select_tool(task_text, {"capabilities": caps}, metrics, policy=policy)
        # Pick the best-ranked tool not already used by an earlier step.
        # Previously only sel["chosen"] was considered, so when one tool
        # ranked first for two categories the second category was dropped
        # silently even though an unused fallback existed.
        chosen = next((r for r in sel["ranked"] if r["tool_id"] not in used), None)
        if not chosen:
            continue
        used.add(chosen["tool_id"])
        sid = f"step-{len(steps) + 1}-{chosen['tool_id'].replace(':', '-')}"
        step = {
            "id": sid,
            "tool": chosen["tool_id"],
            "description": f"{category}: use {chosen['tool_id']}",
            "depends_on": [prev] if prev else [],
            "auto_fallback": True,
        }
        steps.append(step)
        prev = sid
        if len(steps) >= max_steps:
            break
    if not steps:
        raise PlanError(f"no suitable tools found in registry for task: {task_text!r}")
    return {
        "name": "auto-plan",
        "task": task_text,
        "categories": categories,
        "steps": steps,
    }
