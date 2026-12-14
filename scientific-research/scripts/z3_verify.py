#!/usr/bin/env python3
"""Verify logical/arithmetical claims with Z3 when installed.

Accepts a JSON problem spec:
  {"kind": "solve"|"prove", "expr": "<python-ish arithmetic over Int x>", ...}

For "prove", the claim is negated and Z3 checks UNSAT (i.e. the claim is valid).
When z3 is not installed, the problem is saved to a file and the result is
marked "not-executed" — never fabricated as proven.
"""

import argparse
import json
import os
import sys

try:
    import z3
    HAVE_Z3 = True
except Exception:
    z3 = None
    HAVE_Z3 = False


def _to_z3(expr, symbols):
    """Safely translate a restricted arithmetic expression to z3.

    Supported: integers, the listed symbols, + - * / % == != < <= > >= and/or/not.
    Uses z3's own parser via a restricted eval of a Python AST instead of raw eval.
    """
    import ast
    import operator
    ops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
           ast.Div: operator.truediv, ast.Mod: operator.mod, ast.Pow: operator.pow}
    cmp = {ast.Eq: lambda a, b: a == b, ast.NotEq: lambda a, b: a != b,
           ast.Lt: lambda a, b: a < b, ast.LtE: lambda a, b: a <= b,
           ast.Gt: lambda a, b: a > b, ast.GtE: lambda a, b: a >= b}

    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, int):
            return z3.IntVal(node.value)
        if isinstance(node, ast.Name) and node.id in symbols:
            return symbols[node.id]
        if isinstance(node, ast.BinOp) and type(node.op) in ops:
            return ops[type(node.op)](ev(node.left), ev(node.right))
        if isinstance(node, ast.Compare):
            # Python chained-comparison semantics: a < b == c is a<b AND b==c
            parts = []
            left = ev(node.left)
            for op_node, comparator in zip(node.ops, node.comparators):
                if type(op_node) not in cmp:
                    raise ValueError("unsupported comparator")
                right = ev(comparator)
                parts.append(cmp[type(op_node)](left, right))
                left = right
            return z3.And(*parts) if len(parts) > 1 else parts[0]
        if isinstance(node, ast.BoolOp):
            vals = [ev(v) for v in node.values]
            if isinstance(node.op, ast.And):
                return z3.And(*vals)
            return z3.Or(*vals)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return z3.Not(ev(node.operand))
        raise ValueError(f"disallowed node: {ast.dump(node)}")

    import ast as _ast
    return ev(_ast.parse(expr, mode="eval"))


def verify_claim(claim, symbols=("x", "y", "z"), kind="prove"):
    """kind='prove': return 'valid' if the claim is a tautology (negation UNSAT).
    kind='solve': return a model satisfying the claim, or 'unsatisfiable'."""
    if not HAVE_Z3:
        return {"status": "not-executed", "reason": "z3-solver not installed",
                "claim": claim, "hint": "pip install z3-solver"}
    syms = {name: z3.Int(name) for name in symbols}
    try:
        formula = _to_z3(claim, syms)
    except Exception as exc:
        return {"status": "error", "reason": f"cannot translate claim: {exc}"}
    s = z3.Solver()
    if kind == "prove":
        s.add(z3.Not(formula))
        res = s.check()
        if res == z3.unsat:
            return {"status": "valid", "claim": claim, "method": "negation is UNSAT"}
        if res == z3.sat:
            model = s.model()
            return {"status": "invalid", "claim": claim,
                    "countermodel": {str(d): str(model[d]) for d in model}}
        return {"status": "unknown", "claim": claim}
    else:
        s.add(formula)
        if s.check() == z3.sat:
            model = s.model()
            return {"status": "satisfiable", "witness": {str(d): str(model[d]) for d in model}}
        return {"status": "unsatisfiable", "claim": claim}


def main():
    parser = argparse.ArgumentParser(description="Verify claims with Z3 (optional engine).")
    parser.add_argument("--claim", required=True, help="Restricted arithmetic claim over Int symbols")
    parser.add_argument("--kind", choices=["prove", "solve"], default="prove")
    parser.add_argument("--symbols", default="x,y,z")
    parser.add_argument("--out", help="Save the claim to this file when z3 is unavailable")
    args = parser.parse_args()

    result = verify_claim(args.claim, tuple(s.strip() for s in args.symbols.split(",")), args.kind)
    result["engine"] = "z3" if HAVE_Z3 else "unavailable"
    if not HAVE_Z3 and args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump({"claim": args.claim, "kind": args.kind, "symbols": args.symbols}, fh, indent=2)
        result["saved_to"] = os.path.abspath(args.out)
    print(json.dumps(result, indent=2))
    return 0 if result["status"] in ("valid", "satisfiable", "invalid", "unsatisfiable") else 2


if __name__ == "__main__":
    sys.exit(main())
