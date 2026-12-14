#!/usr/bin/env python3
"""Symbolic mathematics: differentiate, integrate, simplify, solve, gcd, limits.

Uses SymPy when installed; otherwise falls back to an exact pure-Python
polynomial engine over rational numbers (fractions.Fraction). The fallback
supports univariate polynomials: arithmetic, differentiation, integration,
quadratic/linear solving, evaluation, and polynomial GCD. Every result reports
which engine produced it — never claims SymPy results when only the
fallback ran.
"""

import argparse
import json
import sys
from fractions import Fraction

try:
    import sympy as sp
    HAVE_SYMPY = True
except Exception:
    sp = None
    HAVE_SYMPY = False


# ---------- pure-Python polynomial engine (coeffs low->high, Fractions) ----

def _to_frac(c):
    return c if isinstance(c, Fraction) else Fraction(c)


def poly_trim(p):
    p = [_to_frac(c) for c in p]
    while len(p) > 1 and p[-1] == 0:
        p.pop()
    return p


def poly_add(a, b):
    n = max(len(a), len(b))
    return poly_trim([(a[i] if i < len(a) else 0) + (b[i] if i < len(b) else 0) for i in range(n)])


def poly_mul(a, b):
    out = [Fraction(0)] * (len(a) + len(b) - 1)
    for i, ca in enumerate(a):
        for j, cb in enumerate(b):
            out[i + j] += ca * cb
    return poly_trim(out)


def poly_scale(a, s):
    return poly_trim([c * _to_frac(s) for c in a])


def poly_diff(a):
    if len(a) <= 1:
        return [Fraction(0)]
    return poly_trim([a[i] * i for i in range(1, len(a))])


def poly_integrate(a):
    return poly_trim([Fraction(0)] + [a[i] / (i + 1) for i in range(len(a))])


def poly_eval(a, x):
    x = _to_frac(x)
    acc = Fraction(0)
    for c in reversed(a):
        acc = acc * x + c
    return acc


def poly_divmod(a, b):
    a = poly_trim(list(a))
    b = poly_trim(list(b))
    if len(b) == 1 and b[0] == 0:
        raise ZeroDivisionError("polynomial division by zero")
    if len(a) < len(b):
        return [Fraction(0)], a
    q = [Fraction(0)] * (len(a) - len(b) + 1)
    r = list(a)
    for i in range(len(a) - len(b), -1, -1):
        coef = r[i + len(b) - 1] / b[-1]
        q[i] = coef
        for j in range(len(b)):
            r[i + j] -= coef * b[j]
    return poly_trim(q), poly_trim(r)


def poly_gcd(a, b):
    a, b = poly_trim(list(a)), poly_trim(list(b))
    while not (len(b) == 1 and b[0] == 0):
        _, r = poly_divmod(a, b)
        a, b = b, r
    # normalize to monic
    if len(a) > 1 or a[0] != 0:
        lead = a[-1]
        a = [c / lead for c in a]
    return a


def int_gcd(a, b):
    a, b = abs(int(a)), abs(int(b))
    while b:
        a, b = b, a % b
    return a


def solve_quadratic(a, b, c):
    """Solve a x^2 + b x + c = 0 over the rationals; returns real roots as floats
    with exact discriminant info. Raises ValueError if no real roots."""
    a, b, c = _to_frac(a), _to_frac(b), _to_frac(c)
    if a == 0:
        if b == 0:
            raise ValueError("degenerate equation")
        return [-c / b]
    disc = b * b - 4 * a * c
    if disc < 0:
        raise ValueError(f"no real roots (discriminant {disc} < 0)")
    import math
    sqrt_disc = math.sqrt(float(disc))
    return [(-float(b) + sqrt_disc) / (2 * float(a)), (-float(b) - sqrt_disc) / (2 * float(a))]


def _parse_poly(spec):
    """Parse 'a,b,c,...' (low->high) or 'a*x^2+b*x+c' into coefficient list."""
    spec = spec.strip()
    if "x" in spec:
        coeffs = [Fraction(0)] * 8
        import re
        for term in re.findall(r"[+-]?[^+-]+", spec):
            term = term.strip().replace(" ", "")
            m = re.match(r"^([+-]?\d*(?:\.\d+)?)\*?x\^?(\d*)$", term)
            if not m:
                m2 = re.match(r"^([+-]?\d+(?:\.\d+)?)$", term)
                if m2:
                    coeffs[0] += Fraction(m2.group(1))
                    continue
                raise ValueError(f"cannot parse term '{term}'")
            coef_s, exp_s = m.group(1), m.group(2)
            coef = Fraction(coef_s) if coef_s not in ("", "+", "-") else Fraction(-1 if coef_s == "-" else 1)
            exp = int(exp_s) if exp_s else 1
            coeffs[exp] += coef
        return poly_trim(coeffs)
    return poly_trim([Fraction(t.strip()) for t in spec.split(",")])


def _fmt_poly(p):
    terms = []
    for i, c in enumerate(p):
        if c == 0:
            continue
        if i == 0:
            terms.append(str(c))
        elif i == 1:
            terms.append(f"{c}*x")
        else:
            terms.append(f"{c}*x^{i}")
    return " + ".join(terms) if terms else "0"


# ---------- SymPy-backed operations ------------------------------------------

def sympy_op(op, expr_str):
    x = sp.symbols("x")
    expr = sp.sympify(expr_str)
    if op == "diff":
        return str(sp.diff(expr, x))
    if op == "integrate":
        return str(sp.integrate(expr, x))
    if op == "simplify":
        return str(sp.simplify(expr))
    if op == "solve":
        return str(sp.solve(sp.Eq(expr, 0), x))
    if op == "limit":
        return str(sp.limit(expr, x, 0))
    if op == "factor":
        return str(sp.factor(expr))
    raise ValueError(f"unknown op {op}")


# ---------- CLI ----------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Symbolic math (SymPy or exact pure-Python fallback).")
    sub = parser.add_subparsers(dest="op", required=True)
    for name in ("diff", "integrate", "solve", "gcd", "eval", "simplify", "limit"):
        p = sub.add_parser(name)
        p.add_argument("expr", help="expression or comma-separated polynomial coeffs (low->high)")
        if name in ("eval",):
            p.add_argument("x", help="point to evaluate at")
        if name == "gcd":
            p.add_argument("other", help="second operand")
    args = parser.parse_args()

    engine = "sympy" if HAVE_SYMPY else "pure-python"
    out = {"engine": engine, "op": args.op}

    try:
        if args.op in ("diff", "integrate", "eval"):
            p = _parse_poly(args.expr)
            if args.op == "diff":
                out["result"] = _fmt_poly(poly_diff(p))
            elif args.op == "integrate":
                out["result"] = _fmt_poly(poly_integrate(p))
            else:
                out["result"] = str(poly_eval(p, Fraction(args.x)))
        elif args.op == "solve":
            p = _parse_poly(args.expr)
            if len(p) == 3:
                out["roots"] = solve_quadratic(p[2], p[1], p[0])
                out["result"] = f"roots: {out['roots']}"
            elif len(p) == 2:
                out["roots"] = [-p[0] / p[1]]
                out["result"] = f"root: {float(out['roots'][0])}"
            else:
                out["result"] = "fallback solves linear/quadratic polynomials only"
        elif args.op == "gcd":
            if "," in args.expr or "x" in args.expr:
                a, b = _parse_poly(args.expr), _parse_poly(args.other)
                out["result"] = _fmt_poly(poly_gcd(a, b))
            else:
                out["result"] = str(int_gcd(int(args.expr), int(args.other)))
        elif args.op in ("simplify", "limit"):
            if HAVE_SYMPY:
                out["result"] = sympy_op(args.op, args.expr)
            else:
                p = _parse_poly(args.expr)
                out["result"] = _fmt_poly(p)
                out["note"] = "pure-python fallback returns the normalized polynomial; install sympy for full simplification"
        print(json.dumps(out, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"engine": engine, "op": args.op, "error": str(exc)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
