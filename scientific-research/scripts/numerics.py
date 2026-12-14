#!/usr/bin/env python3
"""Numerical methods and simulations: Monte Carlo, ODE integration (RK4),
numerical differentiation/integration, root finding, linear systems.

Uses NumPy/SciPy when installed, else pure Python. All stochastic routines
take an explicit seed and report it, so runs are reproducible.
"""

import argparse
import ast
import json
import math
import operator
import random
import sys

_SAFE_BINOPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
                ast.Div: operator.truediv, ast.Pow: operator.pow, ast.Mod: operator.mod}
_SAFE_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_SAFE_FUNCS = {name: getattr(math, name) for name in
               ("sin", "cos", "tan", "exp", "log", "log10", "sqrt", "fabs", "floor", "ceil")}


def safe_eval(expr, x):
    """Evaluate a restricted arithmetic expression in x. Never raw-evaluates input."""
    tree = ast.parse(expr, mode="eval")

    def _ev(node):
        if isinstance(node, ast.Expression):
            return _ev(node.body)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, (int, float)):
                return node.value
            raise ValueError("only numeric constants allowed")
        if isinstance(node, ast.Name):
            if node.id == "x":
                return x
            raise ValueError(f"unknown name '{node.id}'")
        if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_BINOPS:
            return _SAFE_BINOPS[type(node.op)](_ev(node.left), _ev(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_UNARY:
            return _SAFE_UNARY[type(node.op)](_ev(node.operand))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            fn = _SAFE_FUNCS.get(node.func.id)
            if fn is None:
                raise ValueError(f"function '{node.func.id}' not allowed")
            return fn(*[_ev(a) for a in node.args])
        raise ValueError(f"disallowed expression: {ast.dump(node)}")

    return _ev(tree)

try:
    import numpy as np
    HAVE_NUMPY = True
except Exception:
    np = None
    HAVE_NUMPY = False

try:
    from scipy import integrate as _sci_integrate
    HAVE_SCIPY = True
except Exception:
    _sci_integrate = None
    HAVE_SCIPY = False


def monte_carlo_pi(n, seed=0):
    rng = random.Random(seed)
    inside = 0
    for _ in range(n):
        x, y = rng.random(), rng.random()
        if x * x + y * y <= 1.0:
            inside += 1
    estimate = 4.0 * inside / n
    # standard error of the estimate
    p = inside / n
    se = 4.0 * math.sqrt(p * (1 - p) / n) if n > 0 else float("nan")
    return {"estimate": estimate, "std_error": se, "n": n, "seed": seed}


def rk4_ode(f, y0, t0, t1, steps):
    """Integrate dy/dt = f(t, y) from t0 to t1 with classic RK4."""
    h = (t1 - t0) / steps
    t, y = t0, list(y0)
    for _ in range(steps):
        k1 = f(t, y)
        k2 = f(t + h / 2, [y[i] + h / 2 * k1[i] for i in range(len(y))])
        k3 = f(t + h / 2, [y[i] + h / 2 * k2[i] for i in range(len(y))])
        k4 = f(t + h, [y[i] + h * k3[i] for i in range(len(y))])
        y = [y[i] + h / 6 * (k1[i] + 2 * k2[i] + 2 * k3[i] + k4[i]) for i in range(len(y))]
        t += h
    return {"t": t, "y": y, "steps": steps}


def exp_growth(t, y):
    return [y[0]]


def logistic(t, y, k=1.0, cap=1.0):
    return [k * y[0] * (1 - y[0] / cap)]


def numerical_derivative(f, x, h=1e-6):
    return (f(x + h) - f(x - h)) / (2 * h)


def numerical_integral(f, a, b, n=10000):
    """Composite Simpson's rule."""
    if n % 2:
        n += 1
    h = (b - a) / n
    s = f(a) + f(b)
    for i in range(1, n):
        s += (4 if i % 2 else 2) * f(a + i * h)
    return s * h / 3


def bisect(f, a, b, tol=1e-12, max_iter=200):
    fa, fb = f(a), f(b)
    if fa * fb > 0:
        raise ValueError("bisect: f(a) and f(b) must have opposite signs")
    for _ in range(max_iter):
        m = (a + b) / 2
        fm = f(m)
        if abs(fm) < tol or (b - a) / 2 < tol:
            return m
        if fa * fm < 0:
            b, fb = m, fm
        else:
            a, fa = m, fm
    return (a + b) / 2


def solve_linear(A, b):
    """Gaussian elimination with partial pivoting. Pure Python."""
    n = len(A)
    M = [list(map(float, A[i])) + [float(b[i])] for i in range(n)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < 1e-15:
            raise ValueError("singular matrix")
        M[col], M[piv] = M[piv], M[col]
        for r in range(col + 1, n):
            factor = M[r][col] / M[col][col]
            for c in range(col, n + 1):
                M[r][c] -= factor * M[col][c]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        x[r] = (M[r][n] - sum(M[r][c] * x[c] for c in range(r + 1, n))) / M[r][r]
    return x


def main():
    parser = argparse.ArgumentParser(description="Numerical methods with reproducible seeds.")
    sub = parser.add_subparsers(dest="op", required=True)

    p = sub.add_parser("monte-carlo-pi")
    p.add_argument("--n", type=int, default=100000)
    p.add_argument("--seed", type=int, default=0)

    p = sub.add_parser("rk4")
    p.add_argument("--model", choices=["exp", "logistic"], default="exp")
    p.add_argument("--y0", type=float, default=1.0)
    p.add_argument("--t0", type=float, default=0.0)
    p.add_argument("--t1", type=float, default=1.0)
    p.add_argument("--steps", type=int, default=1000)

    p = sub.add_parser("derivative")
    p.add_argument("--expr", default="x**3")
    p.add_argument("--x", type=float, default=2.0)

    p = sub.add_parser("integral")
    p.add_argument("--expr", default="x**2")
    p.add_argument("--a", type=float, default=0.0)
    p.add_argument("--b", type=float, default=1.0)
    p.add_argument("--n", type=int, default=10000)

    p = sub.add_parser("bisect")
    p.add_argument("--expr", default="x**3 - x - 2")
    p.add_argument("--a", type=float, default=1.0)
    p.add_argument("--b", type=float, default=2.0)

    p = sub.add_parser("solve-linear")
    p.add_argument("--matrix", required=True, help="JSON rows, e.g. '[[2,1],[1,3]]'")
    p.add_argument("--rhs", required=True, help="JSON vector, e.g. '[3,5]'")

    args = parser.parse_args()
    out = {"op": args.op, "numpy": HAVE_NUMPY, "scipy": HAVE_SCIPY}
    try:
        if args.op == "monte-carlo-pi":
            out["result"] = monte_carlo_pi(args.n, args.seed)
        elif args.op == "rk4":
            f = exp_growth if args.model == "exp" else (lambda t, y: logistic(t, y))
            res = rk4_ode(f, [args.y0], args.t0, args.t1, args.steps)
            out["result"] = res
            if args.model == "exp":
                out["exact"] = args.y0 * math.exp(args.t1 - args.t0)
                out["abs_error"] = abs(res["y"][0] - out["exact"])
        elif args.op == "derivative":
            out["result"] = numerical_derivative(lambda v: safe_eval(args.expr, v), args.x)
        elif args.op == "integral":
            out["result"] = numerical_integral(lambda v: safe_eval(args.expr, v), args.a, args.b, args.n)
        elif args.op == "bisect":
            f = lambda v: safe_eval(args.expr, v)
            out["root"] = bisect(f, args.a, args.b)
            out["residual"] = f(out["root"])
        elif args.op == "solve-linear":
            A = json.loads(args.matrix)
            b = json.loads(args.rhs)
            x = solve_linear(A, b)
            out["solution"] = x
            out["residual"] = [sum(A[i][j] * x[j] for j in range(len(x))) - b[i] for i in range(len(x))]
        print(json.dumps(out, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({**out, "error": str(exc)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
