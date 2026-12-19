"""Git workflow actions with independent approvals and bounded reports."""
import argparse
import os
from pathlib import Path
import json
import re
import subprocess
import sys

KINDS = ("feat", "fix", "docs", "test", "refactor", "chore", "perf", "ci", "build", "style", "revert")


def run(*args):
    return subprocess.run(list(args), check=True, capture_output=True,
                          stdin=subprocess.DEVNULL, timeout=30).stdout


def git(*args):
    return run("git", "--no-pager", "--literal-pathspecs", *args)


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
        login()
        data = json.loads(run("gh", "pr", "view", args[1], "--repo", github_repo(), "--json", FIELDS))
        return summary(data)
    raise ValueError


FIELDS = "state,isDraft,mergeable,reviewDecision,statusCheckRollup"


class Refused(Exception):
    """Only use fixed messages and known categories."""


def require(condition, message="Invalid arguments or repository state"):
    if not condition:
        raise Refused(message)


def github_repo():
    url = git("config", "--get", "remote.origin.url").decode().strip()
    match = re.fullmatch(r"(?:https://github\.com/|(?:ssh://)?git@github\.com[:/])"
                         r"([A-Za-z0-9-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?", url)
    require(match and not match[1].endswith(("/.", "/..")), "Expected GitHub origin")
    return match[1]


def login():
    try:
        run("gh", "auth", "status")
    except FileNotFoundError:
        raise Refused("gh unavailable")
    except subprocess.CalledProcessError:
        raise Refused("gh authentication unavailable. Check login and connectivity.")


def summary(data):
    require(isinstance(data, dict))
    review = data.get("reviewDecision") or "UNKNOWN"
    checks = data.get("statusCheckRollup")
    require(data.get("state") in ("OPEN", "CLOSED", "MERGED")
            and type(data.get("isDraft")) is bool
            and data.get("mergeable") in ("MERGEABLE", "CONFLICTING", "UNKNOWN")
            and review in ("APPROVED", "CHANGES_REQUESTED", "REVIEW_REQUIRED", "UNKNOWN")
            and isinstance(checks, list))
    counts = dict(ok=0, failed=0, pending=0, other=0)
    for check in checks:
        require(isinstance(check, dict))
        value = check.get("conclusion") or check.get("state") or check.get("status")
        if value == "SUCCESS":
            counts["ok"] += 1
        elif value in ("FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE"):
            counts["failed"] += 1
        elif value in ("PENDING", "QUEUED", "IN_PROGRESS", "WAITING", "REQUESTED", "EXPECTED"):
            counts["pending"] += 1
        else:
            counts["other"] += 1
    return ("{state} draft={isDraft} mergeable={mergeable}".format(**data)
            + f" review={review} checks " + " ".join(f"{k}={v}" for k, v in counts.items()))


_SECRET_WORD = (r"(?:api[_-]?key|access[_-]?key|private[_-]?key|key|token|secret|"
                r"password|passwd|credentials?|session|cookie|auth)")
PATTERNS = {
    # Name segments separated by _ or - so MONKEY=/AUTHOR= do not match,
    # while SESSION_ID=, auth_token=, secret_value=, COOKIE: do.
    "assignment": (r"\b(?:[A-Za-z0-9]+[_-])*" + _SECRET_WORD +
                   r"(?:[_-][A-Za-z0-9]+)*\s*[:=]\s*\S"),
    "json": (r"""["'](?:[A-Za-z0-9]+[_-])*""" + _SECRET_WORD +
             r"""(?:[_-][A-Za-z0-9]+)*["']\s*:\s*\S"""),
    "token": r"\b(?:sk-|gh[pousr]_|github_pat_|glpat-|xox[baprs]-|AKIA)[\w.-]+",
    "jwt": r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b",
    "bearer": r"\bBearer\s+\S+",
    "private-key": r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----",
}


def scan(text):
    hits = [name for name, pattern in PATTERNS.items() if re.search(pattern, text, re.I)]
    require(not hits, "Secret detected: " + ", ".join(hits))


def branch_name(name):
    require(re.fullmatch(r"(?:" + "|".join(KINDS) + r")/[a-z0-9]+(?:-[a-z0-9]+)*", name),
            "Invalid workflow branch")
    return name


def remote(*names):
    refs = ["refs/heads/" + name for name in names]
    rows = git("ls-remote", "--heads", "origin", *refs).decode().splitlines()
    found = dict(row.split("\t")[::-1] for row in rows)
    return [found.get(ref) for ref in refs]


def base_ref(base):
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]*", base))
    git("check-ref-format", "refs/heads/" + base)
    return "refs/heads/" + base


def create_branch(a):
    ref = base_ref(a.base)
    name = branch_name(a.name)
    require(not git("branch", "--list", name), "Branch already exists")
    if not a.allow_dirty:
        require(not git("status", "--porcelain", "-z", "-uall", "--ignore-submodules=none"),
                "Dirty working tree")
    oid = git("rev-parse", "--verify", ref).decode().strip()
    current, duplicate = remote(a.base, name)
    require(current == oid, "Base missing or stale")
    require(not duplicate, "Remote branch already exists")
    git("switch", "--no-overwrite-ignore", "-c", name, oid)
    return "Branch created"


def commit(a):
    require(re.fullmatch(r"(?:" + "|".join(KINDS) + r")(?:\([\w.-]+\))?!?: \S.*", a.message),
            "Invalid commit message")
    scan(a.message)
    for name in a.files:
        path = Path(name)
        require(not name.startswith(("-", ":", "/")) and "\\" not in name
                and path.as_posix() == name and ".." not in path.parts
                and ".git" not in path.parts and path.absolute() == path.resolve()
                and path.is_file(), "Invalid file path")
        scan(name)
        scan(path.read_bytes().decode("utf-8"))
    require(not git("ls-files", "-u"), "Unmerged paths")
    staged = set(git("diff", "--cached", "--no-renames", "--name-only", "-z", "--", *a.files).split(b"\0"))
    unstaged = set(git("diff", "--no-renames", "--name-only", "-z", "--", *a.files).split(b"\0"))
    require(not (staged & unstaged - {b""}), "Partially staged file")
    git("add", "--", *a.files)
    for name in a.files:
        scan(git("cat-file", "blob", ":" + name).decode("utf-8"))
    git("commit", "--only", "-m", a.message, "--", *a.files)
    return "Committed"


def publish(a, name):
    login()
    if a.action == "push":
        urls = git("remote", "get-url", "--push", "--all", "origin").splitlines()
        require(urls == [git("remote", "get-url", "origin").strip()], "Ambiguous push target")
        ref = "refs/heads/" + name
        git("-c", "remote.origin.mirror=false", "push", "--no-follow-tags",
            "--recurse-submodules=no", "origin", ref + ":" + ref)
        return "Pushed"
    base_ref(a.base)
    require(a.base != name)
    sections = ["Tujuan", "Perubahan", "Risiko", "Verifikasi"]
    body = "\n\n".join(f"## {key}\n{getattr(a, key.lower())}" for key in sections)
    scan(a.title + "\n" + body)
    base, head = remote(a.base, name)
    require(base and head == git("rev-parse", "HEAD").decode().strip(), "Check base and push head first")
    run("gh", "pr", "create", "--repo", github_repo(), "--draft", "--base", a.base, "--head", name,
        "--title", a.title, "--body", body)
    return "Draft PR created"


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Refused("Invalid command or arguments")


def dispatch(args):
    if args and args[0] in ("status", "changelog", "pr"):
        return report(args)
    require(args and args[0] in ("branch", "commit", "push", "draft"))
    action = args[0]
    parser = Parser(prog="workflow.py " + action, allow_abbrev=False, add_help=False)
    flag = "--approve-" + action
    parser.add_argument(flag, dest="approved", action="store_true")
    if action in ("branch", "draft"):
        parser.add_argument("--base", required=True)
    if action == "branch":
        parser.add_argument("name")
        parser.add_argument("--allow-dirty", action="store_true")
    if action == "commit":
        parser.add_argument("--message", required=True)
        parser.add_argument("files", nargs="+")
    if action == "draft":
        for field in ("title", "tujuan", "perubahan", "risiko", "verifikasi"):
            parser.add_argument("--" + field, required=True)
    a = parser.parse_args(args[1:])
    for value in vars(a).values():
        if isinstance(value, str):
            require(value.strip() and not value.startswith("-") and value.isprintable())
    if action == "branch":
        branch_name(a.name)
    if action == "commit":
        require(all(not path.startswith(("-", "/", ":")) and ".." not in Path(path).parts
                    for path in a.files))
    if not a.approved:
        plans = {"branch": "verify origin and switch to new branch",
                 "commit": f"scan and commit {len(getattr(a, 'files', []))} file(s)",
                 "push": "push current branch to origin",
                 "draft": "create GitHub draft for published branch"}
        return f"Dry-run: {plans[action]} requires {flag}"
    require(git("rev-parse", "--show-prefix") == b"\n", "Run from repository root")
    if action == "branch":
        return create_branch(a)
    name = branch_name(git("branch", "--show-current").decode().strip())
    if action == "commit":
        return commit(a)
    a.action = action
    return publish(a, name)


def main(args):
    try:
        print(dispatch(args))
    except Refused as exc:
        print(exc, file=sys.stderr)
        return 1
    except (ValueError, OSError, subprocess.SubprocessError, RecursionError, RuntimeError):
        print("Operation failed. Check arguments, repository and CLI access.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    # Environment must not redirect the approved action to another repo,
    # index, config or helper command.
    for key in list(os.environ):
        if key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE",
                   "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
                   "GIT_COMMON_DIR", "GIT_NAMESPACE", "GIT_PREFIX", "GIT_CONFIG",
                   "GIT_CONFIG_COUNT", "GIT_EXEC_PATH", "GIT_SSH",
                   "GIT_SSH_COMMAND", "GIT_ASKPASS", "SSH_ASKPASS", "GIT_EDITOR",
                   "GIT_SEQUENCE_EDITOR", "GIT_EXTERNAL_DIFF",
                   "GIT_PROXY_COMMAND", "GH_REPO") or \
                key.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_")):
            del os.environ[key]
    os.environ.update(GIT_TERMINAL_PROMPT="0", GH_PROMPT_DISABLED="1",
                      GH_HOST="github.com")
    sys.exit(main(sys.argv[1:]))
