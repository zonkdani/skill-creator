#!/usr/bin/env python3
"""Context-aware tool ranking and selection.

Candidates are ranked by a weighted score over:
  - capability match against the classified task categories/keywords
  - reliability (persisted metrics, Laplace-smoothed)
  - latency (persisted average, lower is better)
  - resource cost (token estimate, lower is better)
"""

import math

from classify import classify, tokenize
from registry import get_capability

DEFAULT_WEIGHTS = {"capability": 0.5, "reliability": 0.2, "latency": 0.15, "cost": 0.15}
DEFAULT_LATENCY = 1.0


def capability_match(cap, task_text, categories=None):
    """Overlap score in [0, 1] between the capability and the task."""
    task_tokens = set(tokenize(task_text))
    cap_keywords = {k.lower() for k in cap.get("keywords", [])}
    cap_categories = {c.lower() for c in cap.get("categories", [])}
    cats = {c.lower() for c in (categories or [])}
    text = (task_text or "").lower()
    score = 0.0
    if task_tokens & cap_keywords:
        score += 0.6 * len(task_tokens & cap_keywords) / max(1, len(task_tokens))
    if cats & cap_categories:
        score += 0.4
    for kw in cap_keywords:
        if " " in kw and kw in text:
            score += 0.2
    return min(1.0, score)


def score_candidate(cap, task_text, metrics, weights=None, categories=None):
    w = dict(DEFAULT_WEIGHTS)
    if weights:
        w.update({k: v for k, v in weights.items() if k in w})
    cap_score = capability_match(cap, task_text, categories)
    reliability = metrics.reliability(cap["id"]) if metrics else 0.5
    latency = metrics.avg_latency(cap["id"]) if metrics else None
    latency = latency if latency is not None else DEFAULT_LATENCY
    tokens = float(cap.get("cost", {}).get("tokens", 100))
    latency_score = 1.0 / (1.0 + latency)
    cost_score = 1.0 / (1.0 + tokens / 1000.0)
    total = (
        w["capability"] * cap_score
        + w["reliability"] * reliability
        + w["latency"] * latency_score
        + w["cost"] * cost_score
    )
    return {
        "tool_id": cap["id"],
        "score": round(total, 6),
        "components": {
            "capability": round(cap_score, 4),
            "reliability": round(reliability, 4),
            "latency_s": round(latency, 4),
            "cost_tokens": tokens,
        },
    }


def rank_candidates(candidates, task_text, metrics=None, weights=None, policy=None, token_budget=None):
    """Rank capability entries for a task. Denied tools are excluded entirely."""
    categories = [c for c, _ in classify(task_text, top_k=5)]
    ranked = []
    for cap in candidates:
        if policy and policy.is_denied(cap["id"]):
            continue
        if token_budget is not None and cap.get("cost", {}).get("tokens", 0) > token_budget:
            continue
        ranked.append(score_candidate(cap, task_text, metrics, weights, categories))
    ranked.sort(key=lambda r: (-r["score"], r["tool_id"]))
    return ranked


def select_tool(task_text, registry, metrics=None, weights=None, policy=None, token_budget=None):
    """Select the best tool for a task.

    Returns a dict with the full ranked list, the chosen tool, and the ordered
    fallback list (denied tools removed, chosen tool excluded).
    """
    candidates = registry.get("capabilities", [])
    ranked = rank_candidates(candidates, task_text, metrics, weights, policy, token_budget)
    chosen = ranked[0] if ranked else None
    fallbacks = [r["tool_id"] for r in ranked[1:]]
    return {
        "task": task_text,
        "chosen": chosen,
        "fallbacks": fallbacks,
        "ranked": ranked,
    }


def fallback_for(reg, failed_tool_id, task_text, metrics=None, policy=None, exclude=None):
    """Pick the next-best allowed alternative after a recoverable failure.

    Never returns a denied tool, so fallbacks cannot be used to bypass policy.
    """
    exclude = set(exclude or [])
    exclude.add(failed_tool_id)
    sel = select_tool(task_text, reg, metrics, policy=policy)
    ordered = ([sel["chosen"]["tool_id"]] if sel["chosen"] else []) + sel["fallbacks"]
    for tool_id in ordered:
        if tool_id not in exclude:
            return tool_id
    return None


def resolve_tool(reg, tool_id):
    cap = get_capability(reg, tool_id)
    if cap is None:
        raise KeyError(f"unknown tool id '{tool_id}'")
    return cap
