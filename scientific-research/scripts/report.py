#!/usr/bin/env python3
"""Generate an automated research report (Markdown) from a session history.

The report separates executed results from unverified claims, lists
falsification attempts, includes uncertainty where recorded, and appends
a reproducibility section (seeds, environment, commands). Never invents
results: only events present in history.jsonl appear in the report.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_env


def _load_events(history_dir):
    path = os.path.join(history_dir, "history.jsonl")
    if not os.path.isfile(path):
        return []
    return [json.loads(ln) for ln in open(path, encoding="utf-8") if ln.strip()]


def generate_report(history_dir, title="Research Report"):
    events = _load_events(history_dir)
    session_path = os.path.join(history_dir, "session.json")
    session = json.load(open(session_path, encoding="utf-8")) if os.path.isfile(session_path) else {}
    env = check_env.detect()

    lines = [f"# {title}", ""]
    lines.append("## Summary")
    records = [e for e in events if e.get("type") == "record"]
    by_status = {}
    for r in records:
        by_status.setdefault(r["status"], []).append(r["experiment"])
    lines.append(f"- Experiments recorded: {len(records)}")
    for status, names in sorted(by_status.items()):
        lines.append(f"- {status}: {len(names)} ({', '.join(sorted(set(names)))})")
    lines.append("")

    lines.append("## Hypotheses and falsification attempts")
    falsified = [r for r in records if r["status"] == "falsified"]
    if falsified:
        for r in falsified:
            lines.append(f"- **FALSIFIED**: {r['experiment']}")
    else:
        lines.append("- No falsified hypotheses recorded in this session.")
    lines.append("")

    lines.append("## Results (executed computations only)")
    for r in records:
        if r["status"] not in ("success", "falsified"):
            continue
        payload = r.get("payload") or {}
        lines.append(f"### {r['experiment']} — {r['status']}")
        result = payload.get("outcome") or payload.get("payload") or payload
        lines.append("```json")
        lines.append(json.dumps(result, indent=2, sort_keys=True, default=str)[:4000])
        lines.append("```")
        lines.append("")

    lines.append("## Verification status")
    unverified = [r["experiment"] for r in records if r["status"] == "unverified"]
    failed = [r["experiment"] for r in records if r["status"] == "failed"]
    lines.append(f"- Verified/executed successfully: {len([r for r in records if r['status'] == 'success'])}")
    lines.append(f"- Unverified (tool/network unavailable): {', '.join(sorted(set(unverified))) or 'none'}")
    lines.append(f"- Failed: {', '.join(sorted(set(failed))) or 'none'}")
    lines.append("")
    lines.append("## Reproducibility")
    lines.append(f"- Python: {env['python']}")
    lines.append(f"- Engines available: {', '.join(k for k, v in env['engines'].items() if v) or 'pure-python only'}")
    lines.append(f"- Session seed: {session.get('seed', 'n/a')}")
    lines.append("- Commands: `python3 scripts/run_experiment.py <spec.json> --history <dir>`; "
                 "`python3 scripts/verify_results.py --history <dir>`; `python3 scripts/report.py --history <dir>`")
    lines.append("")
    lines.append("## Integrity statement")
    lines.append("Every number above comes from an executed computation recorded in the "
                 "append-only history. Nothing in this report is fabricated; items that could "
                 "not be executed are listed as unverified or failed.")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description="Generate a research report from history.")
    parser.add_argument("--history", default=".research-history")
    parser.add_argument("--title", default="Research Report")
    parser.add_argument("-o", "--output", help="Output Markdown file (default: stdout)")
    args = parser.parse_args()

    report = generate_report(args.history, args.title)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(report)
        print(f"Report written to {os.path.abspath(args.output)}")
    else:
        print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
