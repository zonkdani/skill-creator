#!/usr/bin/env python3
"""Permission-aware execution and security policy enforcement.

Policy is deny-by-default only for explicitly denied tools; everything else is
allowed unless it matches an approval-required pattern. Alternative tools are
NEVER used to bypass a denial or an approval requirement: fallback selection
explicitly filters out denied tools, and approval-gated actions fail closed
unless the caller passed explicit approval.
"""

import fnmatch
import json
import os


class PermissionDenied(Exception):
    """Raised when a tool/action is explicitly denied by policy."""


class ApprovalRequired(Exception):
    """Raised when an action requires explicit user approval that was not given."""


DEFAULT_POLICY = {
    "denied_tools": [],
    "denied_prefixes": [],
    "approval_required": [],
    "allowed_paths": [],
    "max_parallel": 4,
}


def load_policy(path=None):
    """Load a policy JSON file; fall back to DEFAULT_POLICY when absent."""
    if path and os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            raise ValueError("policy file must contain a JSON object")
        policy = dict(DEFAULT_POLICY)
        policy.update({k: v for k, v in data.items() if k in DEFAULT_POLICY})
        return policy
    return dict(DEFAULT_POLICY)


def _matches_any(value, patterns):
    return any(fnmatch.fnmatchcase(value, pat) for pat in patterns)


class Policy:
    def __init__(self, data=None):
        self.data = dict(DEFAULT_POLICY)
        if data:
            self.data.update({k: v for k, v in data.items() if k in DEFAULT_POLICY})

    @classmethod
    def from_file(cls, path=None):
        return cls(load_policy(path))

    def is_denied(self, tool_id):
        if tool_id in self.data["denied_tools"]:
            return True
        return _matches_any(tool_id, self.data["denied_prefixes"])

    def requires_approval(self, tool_id, action=""):
        target = f"{tool_id} {action}".strip()
        return _matches_any(target, self.data["approval_required"]) or _matches_any(
            tool_id, self.data["approval_required"]
        )

    def check(self, tool_id, action="", approved=False):
        """Enforce policy. Raises PermissionDenied or ApprovalRequired; returns True when allowed."""
        if self.is_denied(tool_id):
            raise PermissionDenied(f"tool '{tool_id}' is denied by security policy")
        if self.requires_approval(tool_id, action) and not approved:
            raise ApprovalRequired(
                f"action '{action or 'execute'}' on '{tool_id}' requires explicit user approval"
            )
        return True

    @property
    def max_parallel(self):
        try:
            return max(1, int(self.data.get("max_parallel", 4)))
        except (TypeError, ValueError):
            return 4
