#!/usr/bin/env python3
"""CLI for conservative Python renames. Emit only structured diagnostics."""
import argparse
import json
import sys
import warnings
from pathlib import Path

from project import check_imports, fingerprint, replace, snapshot
from rename import Blocked, plan
from verify import compare, integrity, is_test, run_suite


class Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse diagnostics can contain untrusted option values.
        raise Blocked("invalid_arguments")


def arguments(argv):
    parser = Parser(allow_abbrev=False)
    commands = parser.add_subparsers(dest="mode", required=True)
    rename = commands.add_parser("rename", allow_abbrev=False)
    rename.add_argument("root", type=Path)
    rename.add_argument("file", type=Path)
    rename.add_argument("old")
    rename.add_argument("new")
    rename.add_argument("--scope", default="")
    action = rename.add_mutually_exclusive_group()
    action.add_argument("--dry-run", action="store_true")
    action.add_argument("--check", action="store_true")
    action.add_argument("--apply", metavar="PLAN_ID")
    check = commands.add_parser("compare")
    check.add_argument("root", type=Path)
    check.add_argument("candidate", type=Path)
    suite = commands.add_parser("suite")
    suite.add_argument("root", type=Path)
    return parser.parse_args(argv)


def process(args, report):
    root = args.root.resolve(strict=True)
    before = snapshot(root)
    if args.mode == "suite":
        run_suite(before, report, "suite")
        return "tested"
    original = check_imports(before)
    if args.mode == "compare":
        after = snapshot(args.candidate.resolve(strict=True))
        integrity(original, check_imports(after))
        compare(before, after, report)
        return "compared"

    target = args.file
    if target not in before or is_test(target):
        raise Blocked("invalid_target")
    updated, edits = plan(before[target], args.old, args.new, args.scope)
    after = dict(before)
    after[target] = updated
    integrity(original, check_imports(after, None if args.scope else args.old))
    plan_id = fingerprint(before, target, updated)
    report.update(plan_id=plan_id, edits=edits)
    if args.apply is not None and args.apply != plan_id:
        raise Blocked("stale_plan")
    if args.check or args.apply is not None:
        compare(before, after, report)
        if args.apply is not None:
            replace(root, before, target, updated)
            return "applied"
        return "checked"
    return "dry_run"


def main(argv=None):
    report = {}
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            report["status"] = process(arguments(argv), report)
    except Blocked as exc:
        report["error"] = str(exc)
    except (SyntaxError, UnicodeError):
        report["error"] = "invalid_source"
    except OSError:
        report["error"] = "filesystem_error"
    except Exception:
        # Never echo input, file names, tracebacks, or captured test output.
        report["error"] = "analysis_error"
    print(json.dumps(report, sort_keys=True))
    return int("error" in report)


if __name__ == "__main__":
    sys.exit(main())
