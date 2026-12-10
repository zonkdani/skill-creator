#!/usr/bin/env python3
"""Dynamic capability registry: load, save, validate, and query capabilities."""

import json
import os

SCHEMA_VERSION = 1
VALID_KINDS = {"skill", "script", "cli", "mcp"}


def empty_registry():
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": None,
        "capabilities": [],
    }


def validate_capability(cap, index=None):
    """Return a list of validation errors for a single capability entry."""
    errors = []
    where = f"capabilities[{index}]" if index is not None else "capability"
    if not isinstance(cap, dict):
        return [f"{where}: must be an object"]
    for field in ("id", "kind", "name"):
        if not cap.get(field) or not isinstance(cap.get(field), str):
            errors.append(f"{where}: '{field}' is required and must be a string")
    if cap.get("kind") not in VALID_KINDS:
        errors.append(f"{where}: kind must be one of {sorted(VALID_KINDS)}")
    if not isinstance(cap.get("keywords", []), list):
        errors.append(f"{where}: 'keywords' must be a list of strings")
    if not isinstance(cap.get("categories", []), list):
        errors.append(f"{where}: 'categories' must be a list of strings")
    cost = cap.get("cost", {})
    if not isinstance(cost, dict) or not isinstance(cost.get("tokens", 0), (int, float)):
        errors.append(f"{where}: 'cost.tokens' must be a number")
    return errors


def validate_registry(reg):
    """Return a list of validation errors for a full registry document."""
    errors = []
    if not isinstance(reg, dict):
        return ["registry: root must be an object"]
    if reg.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"registry: schema_version must be {SCHEMA_VERSION}")
    caps = reg.get("capabilities")
    if not isinstance(caps, list):
        return errors + ["registry: 'capabilities' must be a list"]
    seen = set()
    for i, cap in enumerate(caps):
        errors.extend(validate_capability(cap, i))
        cid = cap.get("id") if isinstance(cap, dict) else None
        if cid in seen:
            errors.append(f"capabilities[{i}]: duplicate id '{cid}'")
        seen.add(cid)
    return errors


def load_registry(path):
    with open(path, encoding="utf-8") as fh:
        reg = json.load(fh)
    errors = validate_registry(reg)
    if errors:
        raise ValueError("invalid registry: " + "; ".join(errors))
    return reg


def save_registry(path, reg):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    errors = validate_registry(reg)
    if errors:
        raise ValueError("refusing to save invalid registry: " + "; ".join(errors))
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(reg, fh, indent=2, sort_keys=True)
        fh.write("\n")
    os.replace(tmp, path)


def upsert_capability(reg, cap):
    """Insert or replace a capability by id. Returns the capability id."""
    errors = validate_capability(cap)
    if errors:
        raise ValueError("; ".join(errors))
    caps = reg.setdefault("capabilities", [])
    for i, existing in enumerate(caps):
        if existing.get("id") == cap["id"]:
            caps[i] = cap
            return cap["id"]
    caps.append(cap)
    return cap["id"]


def remove_capability(reg, cap_id):
    caps = reg.get("capabilities", [])
    reg["capabilities"] = [c for c in caps if c.get("id") != cap_id]


def get_capability(reg, cap_id):
    for cap in reg.get("capabilities", []):
        if cap.get("id") == cap_id:
            return cap
    return None


def find_capabilities(reg, keywords=None, categories=None, kinds=None):
    """Return capabilities matching any keyword/category/kind filter."""
    keywords = {k.lower() for k in (keywords or [])}
    categories = {c.lower() for c in (categories or [])}
    kinds = set(kinds or [])
    out = []
    for cap in reg.get("capabilities", []):
        if kinds and cap.get("kind") not in kinds:
            continue
        cap_keywords = {k.lower() for k in cap.get("keywords", [])}
        cap_categories = {c.lower() for c in cap.get("categories", [])}
        if keywords and not (keywords & cap_keywords):
            continue
        if categories and not (categories & cap_categories):
            continue
        if not keywords and not categories and not kinds:
            out.append(cap)
            continue
        if keywords or categories:
            out.append(cap)
    return out
