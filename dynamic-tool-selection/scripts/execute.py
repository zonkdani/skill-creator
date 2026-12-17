#!/usr/bin/env python3
"""Workflow executor: sequential + parallel execution, checkpoints, structured
logs, fallback re-routing, loop prevention, permission enforcement, and
result validation.

Execution honesty: only capabilities of kind 'cli' and 'script' are executed
locally via subprocess. 'skill' and 'mcp' steps are planned and emitted as
instructions for the host agent (status 'deferred'), never faked as executed.
"""

import hashlib
import json
import re
import os
import subprocess
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from permissions import ApprovalRequired, PermissionDenied, command_gate_targets, extract_subcommand
from plan import topo_levels, validate_workflow
from registry import get_capability
from selector import fallback_for
from validate import validate_output

DEFAULT_TIMEOUT = 30
GLOBAL_STEP_CAP = 64


class ExecutionError(Exception):
    pass


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _hash_args(args):
    return hashlib.sha256(json.dumps(args, sort_keys=True, default=str).encode()).hexdigest()[:16]


class RunContext:
    def __init__(self, state_dir, run_id):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", str(run_id)) or ".." in str(run_id):
            raise ExecutionError(f"invalid run_id {run_id!r}")
        self.state_dir = state_dir
        self.run_id = run_id
        self.logs_dir = os.path.join(state_dir, "logs")
        self.ckpt_dir = os.path.join(state_dir, "checkpoints")
        os.makedirs(self.logs_dir, exist_ok=True)
        os.makedirs(self.ckpt_dir, exist_ok=True)
        self.log_path = os.path.join(self.logs_dir, f"{run_id}.jsonl")
        self.ckpt_path = os.path.join(self.ckpt_dir, f"{run_id}.json")

    def log(self, event, **fields):
        record = {"ts": _now(), "run_id": self.run_id, "event": event, **fields}
        with open(self.log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, sort_keys=True) + "\n")

    def save_checkpoint(self, completed):
        tmp = f"{self.ckpt_path}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"run_id": self.run_id, "saved_at": _now(), "completed": completed}, fh, indent=2)
        os.replace(tmp, self.ckpt_path)

    def load_checkpoint(self):
        if os.path.isfile(self.ckpt_path):
            try:
                with open(self.ckpt_path, encoding="utf-8") as fh:
                    return json.load(fh).get("completed", {})
            except (OSError, ValueError):
                return {}
        return {}


def _run_command(command, args, timeout):
    argv = list(command) + [str(a) for a in (args or [])]
    started = time.monotonic()
    try:
        proc = subprocess.run(
            argv,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
        latency = time.monotonic() - started
        out = (proc.stdout or b"").decode("utf-8", "replace")
        err = (proc.stderr or b"").decode("utf-8", "replace")
        return proc.returncode, out + (("\n" + err) if err else ""), latency, None
    except subprocess.TimeoutExpired:
        return 124, "", time.monotonic() - started, f"timeout after {timeout}s"
    except OSError as exc:
        return 127, "", time.monotonic() - started, str(exc)


def _execute_step(step, reg, policy, metrics, ctx, approved, token_budget):
    """Execute one step with permission checks, validation, and fallback.

    Returns a step result dict. Never raises for recoverable tool failures.
    """
    tool_id = step.get("tool")
    command = step.get("command")
    args = step.get("args", [])
    attempts = []
    visited = set()
    max_attempts = int(step.get("max_attempts", 3))
    timeout = float(step.get("timeout", DEFAULT_TIMEOUT))
    tried = []

    candidate_tools = [tool_id] if tool_id else []
    if step.get("fallback"):
        candidate_tools.extend(step["fallback"])

    attempt = 0
    while attempt < max_attempts:
        attempt += 1
        current = None
        if candidate_tools:
            current = candidate_tools[0]
        elif command:
            current = None
        # loop prevention: same tool + same args may only be attempted once per run
        if current:
            key = (current, _hash_args(args))
            if key in visited:
                attempts.append({"tool": current, "status": "skipped", "reason": "loop prevention: already attempted"})
                break
            visited.add(key)
        # Gate on the real subcommand, not the first token: global flags
        # (git -C /repo push), wrappers (env FOO=1 git push, privilege wrappers,
        # sh -c 'git push') and absolute paths must not bypass a
        # denied/approval subcommand entry. command_gate_targets returns
        # every (executable, subcommand) pair to check, fail-closed.
        try:
            if policy and current:
                # Only executable kinds alias to a command gate; skill:/mcp:/
                # script: ids keep their own identity.
                if current.split(":", 1)[0].lower() in ("cli", "command") or ":" not in current:
                    exe_name = current.split(":", 1)[-1]
                    for gate_exe, gate_action in command_gate_targets([exe_name] + [str(a) for a in args]):
                        policy.check("cli:" + gate_exe, action=gate_action, approved=approved)
                # Also check the tool id as presented (skill:/mcp:/script:).
                policy.check(current, action=extract_subcommand(args), approved=approved)
            elif policy and command:
                for gate_exe, gate_action in command_gate_targets(list(command) + [str(a) for a in args]):
                    policy.check("command:" + gate_exe, action=gate_action, approved=approved)
        except PermissionDenied as exc:
            return _result(step, "denied", str(exc), attempts, 0.0, tool_id=current)
        except ApprovalRequired as exc:
            return _result(step, "approval-required", str(exc), attempts, 0.0, tool_id=current)

        if current:
            cap = get_capability(reg, current)
            if cap is None:
                return _result(step, "failed", f"unknown tool id '{current}'", attempts, 0.0, tool_id=current)
            kind = cap["kind"]
            if kind in ("skill", "mcp"):
                # Delegated to the host agent / MCP runtime; not executed here.
                result = _result(step, "deferred", f"host agent must run {current}", attempts, 0.0, tool_id=current)
                result["instruction"] = {
                    "tool": current,
                    "description": cap.get("description", ""),
                    "args": args,
                }
                return result
            if kind == "script":
                cmd = ["python3", cap["path"]]
            else:
                cmd = [cap["path"]]
            exit_code, output, latency, error = _run_command(cmd, args, timeout)
        else:
            exit_code, output, latency, error = _run_command(command, args, timeout)
            current = "command:" + " ".join(command)

        ok, reasons = validate_output(step, output, exit_code)
        if error:
            reasons.append(error)
            ok = False
        if metrics and current:
            metrics.record(current, ok, latency, error="; ".join(reasons) if not ok else None)
        attempts.append(
            {
                "tool": current,
                "exit_code": exit_code,
                "latency": round(latency, 3),
                "ok": ok,
                "reasons": reasons,
            }
        )
        ctx.log("step_attempt", step=step.get("id"), tool=current, ok=ok, reasons=reasons)
        if ok:
            return _result(step, "success", None, attempts, latency, output=output, tool_id=current)
        # recoverable failure: choose an alternative (never a denied one)
        tried.append(current)
        if candidate_tools:
            candidate_tools.pop(0)
        if step.get("auto_fallback") and current and tool_id:
            nxt = fallback_for(reg, current, step.get("description", ""), metrics, policy=policy, exclude=tried)
            if nxt and nxt not in candidate_tools:
                candidate_tools.insert(0, nxt)
        if not candidate_tools and not command:
            break
    return _result(step, "failed", "all attempts failed", attempts, 0.0, tool_id=tool_id)


_SECRET_RES = [
    re.compile(r"(?i)\b(sk-[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{16,}|AKIA[0-9A-Z]{16}|xox[baprs]-[A-Za-z0-9-]{10,})"),
    re.compile(r"(?i)(api[_-]?key|client_secret|access_token|password|passwd|secret)\s*[:=]\s*\S+"),
    re.compile(r"(?i)authorization\s*:\s*bearer\s+\S+"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
]


def _redact(text):
    if not text:
        return text
    out = str(text)
    for rx in _SECRET_RES:
        out = rx.sub("[REDACTED]", out)
    return out


def _result(step, status, error, attempts, latency, output=None, tool_id=None):
    return {
        "id": step.get("id"),
        "tool": tool_id or step.get("tool"),
        "status": status,
        "output": _redact(output),
        "error": _redact(error),
        "attempts": attempts,
        "duration": round(latency, 3),
    }


def run_workflow(wf, reg, metrics, policy, state_dir, run_id=None, resume=False,
                 dry_run=False, approved=False, max_parallel=None, token_budget=None):
    """Execute a workflow. Returns a run report dict."""
    errors = validate_workflow(wf)
    if errors:
        raise ExecutionError("invalid workflow: " + "; ".join(errors))
    run_id = run_id or uuid.uuid4().hex[:12]
    ctx = RunContext(state_dir, run_id)
    steps = {s["id"]: s for s in wf["steps"]}
    levels = topo_levels(wf["steps"])
    completed = ctx.load_checkpoint() if resume else {}
    ctx.log("run_started", workflow=wf.get("name", "unnamed"), levels=len(levels), resumed=resume)

    # Resume only trusts terminal-success checkpoint entries. Failed,
    # denied, approval-required and skipped steps are re-run (their
    # dependents then re-evaluate against the fresh result and still skip
    # if the dependency fails again); success/deferred/dry-run stay done.
    # Previously every checkpointed result was kept, so a failed step was
    # never retried on resume.
    terminal = ("success", "deferred", "dry-run")
    results = {
        sid: res
        for sid, res in completed.items()
        if sid in steps and isinstance(res, dict) and res.get("status") in terminal
    }
    tokens_used = 0
    executed_steps = 0
    parallel = max_parallel or (policy.max_parallel if policy else 4)

    for level_idx, level in enumerate(levels):
        pending = [sid for sid in level if sid not in results]
        if not pending:
            continue
        if dry_run:
            for sid in pending:
                results[sid] = {"id": sid, "status": "dry-run", "tool": steps[sid].get("tool")}
                ctx.log("step_dry_run", step=sid)
            continue
        if executed_steps + len(pending) > GLOBAL_STEP_CAP:
            raise ExecutionError(f"global step cap {GLOBAL_STEP_CAP} exceeded; possible infinite loop")

        def run_one(sid):
            step = steps[sid]
            deps = step.get("depends_on", []) or []
            dep_outputs = {d: results.get(d, {}).get("output") for d in deps}
            if any(results.get(d, {}).get("status") not in ("success", "deferred", "dry-run") for d in deps):
                return sid, _result(step, "skipped", "dependency failed", [], 0.0)
            ctx.log("step_started", step=sid, tool=step.get("tool"))
            res = _execute_step(step, reg, policy, metrics, ctx, approved, token_budget)
            ctx.log("step_finished", step=sid, status=res["status"])
            return sid, res

        with ThreadPoolExecutor(max_workers=parallel) as pool:
            for sid, res in pool.map(run_one, pending):
                results[sid] = res
                executed_steps += 1
                cap = get_capability(reg, res.get("tool") or "") if res.get("tool") else None
                if cap:
                    tokens_used += cap.get("cost", {}).get("tokens", 0)
                ctx.save_checkpoint(results)
        if token_budget is not None and tokens_used > token_budget:
            raise ExecutionError(f"token budget {token_budget} exceeded ({tokens_used} used)")

    failed = [r for r in results.values() if r.get("status") in ("failed", "denied", "approval-required")]
    status = "success" if not failed else ("partial" if len(failed) < len(results) else "failed")
    report = {
        "run_id": run_id,
        "workflow": wf.get("name", "unnamed"),
        "status": status,
        "started_at": _now(),
        "finished_at": _now(),
        "steps": [results[sid] for sid in [s["id"] for s in wf["steps"]]],
        "tokens_used": tokens_used,
        "checkpoint": ctx.ckpt_path,
        "log": ctx.log_path,
    }
    ctx.log("run_finished", status=status, steps=len(results))
    if metrics:
        metrics.record_workflow(run_id, status, len(results), 0.0)
    return report
