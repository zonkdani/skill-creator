#!/usr/bin/env python3
"""Permission-aware execution and security policy enforcement.

Policy is deny-by-default only for explicitly denied tools; everything else is
allowed unless it matches an approval-required pattern. Alternative tools are
NEVER used to bypass a denial or an approval requirement: fallback selection
explicitly filters out denied tools, and approval-gated actions fail closed
unless the caller passed explicit approval.

Alias rule: ``cli:<name>``, ``command:<name>`` and the bare ``<name>`` denote
the same executable, so denied/approval entries written in any of those
spellings match a tool presented in any other (including subcommand forms
such as ``cli:git push`` vs ``command:git push`` vs ``git push``). Other
kinds (``skill:``, ``mcp:``, ``script:``) are distinct and never alias to an
executable name.
"""

import fnmatch
import json
import os
import re

# Kinds that name a local executable and are therefore interchangeable.
_ALIAS_KINDS = {"cli", "command"}
_GLOB_CHARS = set("*?[")
_ALIAS_PREFIX_RE = re.compile(r"^(cli|command)\s*:\s*", re.IGNORECASE)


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


def _normalize(value):
    """Collapse whitespace and tidy an alias prefix (``cli: echo`` -> ``cli:echo``)."""
    text = " ".join(str(value).split())
    match = _ALIAS_PREFIX_RE.match(text)
    if match:
        text = match.group(1).lower() + ":" + text[match.end():]
    return text


def _alias_spellings(value):
    """All spellings of an executable reference, or just itself for other kinds.

    ``cli:echo`` / ``command:echo`` / ``echo`` (and path forms such as
    ``command:/bin/echo``) all expand to the same set. A subcommand suffix is
    preserved: ``cli:git push`` expands with `` push`` on every spelling.
    When the name itself is a glob (``cli:*``, ``cli:g*``) the bare spelling
    is omitted, so the pattern cannot match unrelated kinds (``skill:foo``)
    through a bare ``*``.
    """
    text = _normalize(value)
    if not text:
        return {text}
    head, sep, rest = text.partition(" ")
    suffix = (" " + rest) if sep else ""
    kind, colon, name = head.partition(":")
    if colon and kind.lower() in _ALIAS_KINDS:
        base = name
    elif not colon:
        base = head
    else:
        # skill:/mcp:/script:/glob-kind references keep their own identity.
        return {text}
    # Unwrap nested alias prefixes: command:cli:echo -> echo.
    while True:
        match = _ALIAS_PREFIX_RE.match(base)
        if not match:
            break
        base = base[match.end():]
    if not base:
        return {text}
    if "/" in base and not (_GLOB_CHARS & set(base)):
        # /bin/echo, ./echo and echo are the same executable name.
        base = base.rstrip("/").rsplit("/", 1)[-1] or base
    spellings = {text, f"cli:{base}{suffix}", f"command:{base}{suffix}"}
    if not (_GLOB_CHARS & set(base)):
        spellings.add(f"{base}{suffix}")
    return spellings


def _matches_any(value, patterns):
    """Glob-match ``value`` against patterns, alias-aware on both sides."""
    value_spellings = _alias_spellings(value)
    for pat in patterns or []:
        for pat_spelling in _alias_spellings(pat):
            if any(fnmatch.fnmatchcase(v, pat_spelling) for v in value_spellings):
                return True
    return False


def _equals_any(value, entries):
    """Exact (non-glob) alias-aware equality against a list of entries."""
    value_spellings = _alias_spellings(value)
    return any(value_spellings & _alias_spellings(entry) for entry in entries or [])


class Policy:
    def __init__(self, data=None):
        self.data = dict(DEFAULT_POLICY)
        if data:
            self.data.update({k: v for k, v in data.items() if k in DEFAULT_POLICY})

    @classmethod
    def from_file(cls, path=None):
        return cls(load_policy(path))

    def is_denied(self, tool_id, action=""):
        """True when the tool (or tool+subcommand) is denied, in any alias spelling."""
        targets = [tool_id]
        if action:
            targets.append(f"{tool_id} {action}".strip())
        for target in targets:
            if _equals_any(target, self.data["denied_tools"]):
                return True
            if _matches_any(target, self.data["denied_prefixes"]):
                return True
        return False

    def requires_approval(self, tool_id, action=""):
        target = f"{tool_id} {action}".strip()
        return _matches_any(target, self.data["approval_required"]) or _matches_any(
            tool_id, self.data["approval_required"]
        )

    def check(self, tool_id, action="", approved=False):
        """Enforce policy. Raises PermissionDenied or ApprovalRequired; returns True when allowed."""
        if self.is_denied(tool_id, action):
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


# --- Subcommand gate extraction -------------------------------------------
# The gate must find the real subcommand even when global flags, wrappers or
# env assignments precede it: `git -C /repo push`, `env FOO=1 git push`,
# `/usr/bin/git --git-dir=/x push`, `sh -c 'git push'`.
# First non-flag token wins, so `git commit -m push` gates "commit", not the
# message, and `git -C /repo status` does not match a `git push` gate.

_WRAPPERS = {"env", "sudo", "command", "exec", "nohup", "nice", "timeout", "stdbuf", "setsid"}
_SHELLS = {"sh", "bash", "zsh", "dash", "ash", "ksh"}
# Flags that consume the following token as their value (global options of
# common tools + wrapper options). Unknown flags are assumed boolean; a
# value-taking unknown flag can still hide a subcommand, so callers also
# gate-check every remaining non-flag token when it matches a policy entry
# (see Policy.check_command).
_VALUE_FLAGS = {
    "-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path",
    "--config-env", "--super-prefix", "-u", "--user", "-g", "--group",
    "-h", "--host", "-p", "--prompt", "-o", "--output", "-e", "--error",
    "-i", "--input", "-n", "--adjustment", "-k", "--kill-after",
    "-s", "--signal", "--chdir", "--context", "--unset", "--block-signal",
    "--default-signal", "--ignore-signal", "--role", "--type", "-t",
    "--timeout", "--signal", "-D", "--directory",
}
_ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


def _basename(token):
    return str(token).rstrip("/").rsplit("/", 1)[-1]


def _skip_flags(tokens):
    """Yield tokens with flags (and known flag values) removed."""
    i = 0
    while i < len(tokens):
        tok = str(tokens[i])
        if tok == "--":
            i += 1
            continue
        if tok.startswith("-") and tok != "-":
            if "=" in tok:
                i += 1
                continue
            if tok in _VALUE_FLAGS:
                i += 2
                continue
            # Attached value form, e.g. -C/repo, -cfoo=bar, -n5.
            if len(tok) > 2 and tok[:2] in _VALUE_FLAGS:
                i += 1
                continue
            i += 1
            continue
        yield tok
        i += 1


def extract_subcommand(tokens):
    """First non-flag token (the subcommand), or 'execute' when none."""
    for tok in _skip_flags(list(tokens or [])):
        if _ENV_ASSIGN_RE.match(tok):
            continue
        return tok
    return "execute"


def _unwrap(argv):
    """Strip wrappers/env assignments. Returns (executable, rest_tokens).

    For shell wrappers (`sh -c '...'`) returns (shell, [script]) and the
    caller parses the script. Returns (None, []) for an empty argv.
    """
    tokens = [str(t) for t in (argv or [])]
    while tokens:
        exe = _basename(tokens[0])
        rest = tokens[1:]
        if exe in _SHELLS:
            # sh -c SCRIPT [name args...]; also sh -lc SCRIPT.
            for idx, tok in enumerate(rest):
                if tok.startswith("-") and "c" in tok[1:] and idx + 1 < len(rest):
                    return exe, [rest[idx + 1]]
            return exe, rest
        if exe == "env":
            rest = [t for t in _skip_flags(rest) if not _ENV_ASSIGN_RE.match(t)]
            # _skip_flags dropped flag values; env assignments dropped above.
            tokens = rest
            continue
        if exe in _WRAPPERS:
            rest = list(_skip_flags(rest))
            if exe == "timeout" and rest and re.fullmatch(r"[0-9]+(\.[0-9]+)?[smhd]?", rest[0]):
                rest = rest[1:]
            tokens = rest
            continue
        if _ENV_ASSIGN_RE.match(tokens[0]):
            tokens = rest
            continue
        return exe, rest
    return None, []


def command_gate_targets(argv):
    """All (executable, subcommand) pairs a raw argv should be gated on.

    Includes the outer wrapper itself (so denying `sudo`/`sh` still works)
    plus the unwrapped inner command; shell scripts are split into segments
    on ; && || | and each segment is gated.
    """
    tokens = [str(t) for t in (argv or [])]
    if not tokens:
        return []
    targets = []
    outer = _basename(tokens[0])
    exe, rest = _unwrap(tokens)
    if exe in _SHELLS and rest and len(rest) == 1 and outer in _SHELLS:
        targets.append((outer, "execute"))
        import shlex

        script = rest[0]
        for segment in re.split(r";|&&|\|\||\|", script):
            try:
                parts = shlex.split(segment)
            except ValueError:
                parts = segment.split()
            if parts:
                targets.extend(command_gate_targets(parts))
        return targets
    if outer != exe:
        targets.append((outer, extract_subcommand(tokens[1:])))
    if exe:
        targets.append((exe, extract_subcommand(rest)))
        # Fail-closed backstop: also surface later non-flag tokens so an
        # unknown value-flag cannot hide a gated subcommand. Callers only
        # block when a token actually matches a denied/approval entry.
        for tok in _skip_flags(rest):
            if not _ENV_ASSIGN_RE.match(tok) and (exe, tok) not in targets:
                targets.append((exe, tok))
    return targets
