"""Read-only Git and GitHub reports. Never echo arbitrary child output."""
import json
import re
import subprocess
import sys

KINDS = ("feat", "fix", "docs", "test", "refactor", "chore", "perf", "ci", "build", "style", "revert")


def run(*args):
    return subprocess.run(args, check=True, capture_output=True,
                          stdin=subprocess.DEVNULL, timeout=30).stdout


def git(*args):
    return run("git", "--no-pager", *args)


def changelog(base):
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./-]*", base) or ".." in base:
        raise ValueError
    oid = git("rev-parse", "--verify", base + "^{commit}").strip()
    if not re.fullmatch(rb"[0-9a-f]{40}(?:[0-9a-f]{24})?", oid):
        raise ValueError
    data = git("log", "--no-show-signature", "--no-merges", "-z",
               "--format=%H%x00%s", oid.decode() + "..HEAD")
    groups = {}
    fields = data.split(b"\0")
    if fields.pop() or len(fields) % 2:
        raise ValueError
    for sha, subject in zip(fields[::2], fields[1::2]):
        if not re.fullmatch(rb"[0-9a-f]{40}(?:[0-9a-f]{24})?", sha):
            raise ValueError
        match = re.match(rb"([a-z]+)(?:\([^)]*\))?!?: ", subject)
        kind = match[1].decode() if match else ""
        groups.setdefault(kind if kind in KINDS else "other", []).append(sha[:12].decode())
    return "\n".join(f"- {key}: {', '.join(ids)}" for key, ids in groups.items()) or "No commits"


def report(args):
    if args == ["status"]:
        rows = git("status", "--porcelain=v1", "-z", "--untracked-files=all")
        conflicts = git("diff", "--name-only", "--diff-filter=U", "-z")
        state = "dirty" if rows else "clean"
        return f"{state}, unmerged paths: {conflicts.count(bytes([0]))}"
    if len(args) == 2 and args[0] == "changelog":
        return changelog(args[1])
    if len(args) == 2 and args[0] == "pr" and re.fullmatch("[1-9][0-9]*", args[1]):
        data = json.loads(run("gh", "pr", "view", args[1], "--json", "state,isDraft,mergeable"))
        if (not isinstance(data, dict) or type(data.get("isDraft")) is not bool
                or data.get("state") not in ("OPEN", "CLOSED", "MERGED")
                or data.get("mergeable") not in ("MERGEABLE", "CONFLICTING", "UNKNOWN")):
            raise ValueError
        return "{state} draft={isDraft} mergeable={mergeable}".format(**data)
    raise ValueError


def main(args):
    try:
        print(report(args))
    except (ValueError, OSError, subprocess.SubprocessError, RecursionError):
        print("Report unavailable. Check arguments, repository and CLI access.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
