#!/usr/bin/env python3
"""Persist task progress and CAPTCHA verification status across a pause.

Maintains a JSON state file so the host agent can pause for human verification,
keep the browser session alive, and resume the task afterwards. Stores only
non-secret data: task description, URL, provider, status, history, progress
notes, and an optional non-secret browser session reference (e.g. a profile
path). Never store cookies, passwords, or other credentials here.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone

DEFAULT_STATE_FILE = ".captcha-state.json"
VALID_STATUSES = {
    "running",
    "awaiting-human-verification",
    "verified",
    "error",
    "blocked",
}


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_state(path):
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return {
        "version": 1,
        "status": "running",
        "task": None,
        "url": None,
        "provider": None,
        "session_ref": None,
        "progress_notes": [],
        "history": [],
    }


def save_state(path, state):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2)
    os.replace(tmp, path)


def record(state, event, **extra):
    entry = {"time": _now(), "event": event}
    entry.update(extra)
    state["history"].append(entry)


def cmd_start(args):
    state = load_state(args.state)
    state["task"] = args.task
    state["status"] = "running"
    state["session_ref"] = args.session_ref
    if args.note:
        state["progress_notes"].append({"time": _now(), "note": args.note})
    record(state, "start", task=args.task)
    save_state(args.state, state)
    return state


def cmd_await_human(args):
    state = load_state(args.state)
    state["status"] = "awaiting-human-verification"
    state["provider"] = args.provider
    state["url"] = args.url
    if args.session_ref:
        state["session_ref"] = args.session_ref
    if args.note:
        state["progress_notes"].append({"time": _now(), "note": args.note})
    record(state, "await-human", provider=args.provider, url=args.url)
    save_state(args.state, state)
    return state


def cmd_verified(args):
    state = load_state(args.state)
    state["status"] = "verified"
    if args.provider:
        state["provider"] = args.provider
    record(state, "verified", provider=state.get("provider"))
    save_state(args.state, state)
    return state


def cmd_error(args):
    state = load_state(args.state)
    state["status"] = "blocked" if args.code == "site-blocked" else "error"
    state["error"] = {"code": args.code, "message": args.message}
    if args.note:
        state["progress_notes"].append({"time": _now(), "note": args.note})
    record(state, "error", code=args.code, message=args.message)
    save_state(args.state, state)
    return state


def cmd_resume(args):
    state = load_state(args.state)
    if state["status"] == "awaiting-human-verification":
        print(json.dumps({
            "resumable": False,
            "reason": "still awaiting human verification; complete the challenge in the authorized browser first",
            "state": state,
        }, indent=2))
        return 2
    record(state, "resume")
    state["status"] = "running"
    save_state(args.state, state)
    print(json.dumps({
        "resumable": True,
        "task": state.get("task"),
        "url": state.get("url"),
        "provider": state.get("provider"),
        "session_ref": state.get("session_ref"),
        "progress_notes": state.get("progress_notes", []),
        "message": "Resume the recorded task from its last progress note. Keep the same browser session.",
    }, indent=2))
    return 0


def cmd_status(args):
    state = load_state(args.state)
    print(json.dumps(state, indent=2))
    return 0


def main():
    parser = argparse.ArgumentParser(description="Track task progress across CAPTCHA verification.")
    parser.add_argument("--state", default=DEFAULT_STATE_FILE, help="Path to the JSON state file")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("start", help="Record the task that is starting")
    p.add_argument("--task", required=True, help="Description of the task in progress")
    p.add_argument("--session-ref", help="Non-secret reference to the browser session (e.g. profile path)")
    p.add_argument("--note", help="Initial progress note")
    p.set_defaults(func=cmd_start)

    p = sub.add_parser("await-human", help="Mark the task as paused for human verification")
    p.add_argument("--provider", required=True, help="Detected provider (recaptcha, hcaptcha, turnstile, cloudflare-challenge)")
    p.add_argument("--url", help="URL showing the challenge")
    p.add_argument("--session-ref", help="Non-secret reference to the browser session")
    p.add_argument("--note", help="Why the task is pausing")
    p.set_defaults(func=cmd_await_human)

    p = sub.add_parser("verified", help="Mark the challenge as solved by the human")
    p.add_argument("--provider", help="Provider that was verified")
    p.set_defaults(func=cmd_verified)

    p = sub.add_parser("error", help="Record a verification error or a site block")
    p.add_argument("--code", required=True, help="Error code, e.g. timeout, site-blocked, session-expired")
    p.add_argument("--message", required=True, help="What happened")
    p.add_argument("--note", help="Additional progress note")
    p.set_defaults(func=cmd_error)

    p = sub.add_parser("resume", help="Resume the task after verification")
    p.set_defaults(func=cmd_resume)

    p = sub.add_parser("status", help="Print the current state")
    p.set_defaults(func=cmd_status)

    args = parser.parse_args()
    state = args.func(args)
    if args.command in ("start", "await-human", "verified", "error"):
        print(json.dumps({"ok": True, "status": state["status"]}, indent=2))
        return 0
    return state if isinstance(state, int) else 0


if __name__ == "__main__":
    sys.exit(main())
