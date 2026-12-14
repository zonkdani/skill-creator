#!/usr/bin/env python3
"""Algorithm discovery, optimization, benchmarking, and counterexample search.

- benchmark: time a Python callable spec over repeated runs (min/mean).
- grid-search / hill-climb: optimize an objective over a bounded space.
- counterexample: search a finite space for an input violating a predicate,
  i.e. active falsification of a conjecture.
Pure Python, stdlib only.
"""

import argparse
import itertools
import json
import random
import sys
import time


def benchmark(fn, repeat=5, number=1):
    """Return timing stats for fn()."""
    times = []
    for _ in range(repeat):
        t0 = time.perf_counter()
        for _ in range(number):
            fn()
        times.append(time.perf_counter() - t0)
    return {"repeat": repeat, "number": number, "min": min(times), "mean": sum(times) / len(times)}


def grid_search(objective, bounds, steps=10):
    """bounds: list of (lo, hi). steps: grid points per dimension."""
    grids = []
    for lo, hi in bounds:
        grids.append([lo + (hi - lo) * i / (steps - 1) for i in range(steps)])
    best_x, best_v = None, float("inf")
    for point in itertools.product(*grids):
        v = objective(list(point))
        if v < best_v:
            best_v, best_x = v, list(point)
    return {"best_x": best_x, "best_value": best_v, "evaluations": steps ** len(bounds)}


def hill_climb(objective, start, step=0.1, max_iter=1000, bounds=None):
    current = list(start)
    current_v = objective(current)
    for _ in range(max_iter):
        improved = False
        for i in range(len(current)):
            for delta in (step, -step):
                cand = list(current)
                cand[i] += delta
                if bounds and not (bounds[i][0] <= cand[i] <= bounds[i][1]):
                    continue
                v = objective(cand)
                if v < current_v:
                    current, current_v = cand, v
                    improved = True
        if not improved:
            break
    return {"best_x": current, "best_value": current_v}


def search_counterexample(predicate, space):
    """space: iterable of candidate inputs. predicate(x) is True if x is a
    counterexample (violates the conjectured property). Returns first found."""
    for i, x in enumerate(space):
        if predicate(x):
            return {"found": True, "counterexample": x, "index": i}
    return {"found": False, "searched": i + 1 if space else 0}


def sort_benchmarks(n=1000, seed=0):
    """Compare built-in sort vs merge sort on random data."""
    rng = random.Random(seed)
    data = [rng.random() for _ in range(n)]

    def builtin():
        sorted(data)

    def merge(a):
        if len(a) <= 1:
            return a
        m = len(a) // 2
        left, right = merge(a[:m]), merge(a[m:])
        out, i, j = [], 0, 0
        while i < len(left) and j < len(right):
            if left[i] <= right[j]:
                out.append(left[i]); i += 1
            else:
                out.append(right[j]); j += 1
        return out + left[i:] + right[j:]

    def mergesort():
        merge(list(data))

    return {"n": n, "builtin": benchmark(builtin, repeat=5),
            "mergesort": benchmark(mergesort, repeat=5)}


def main():
    parser = argparse.ArgumentParser(description="Algorithms: benchmark, optimize, falsify.")
    sub = parser.add_subparsers(dest="op", required=True)

    p = sub.add_parser("benchmark")
    p.add_argument("--n", type=int, default=200000, help="loop count for a trivial op")

    p = sub.add_parser("grid-search")
    p.add_argument("--bounds", default="[[-5,5],[-5,5]]", help="JSON list of [lo,hi]")
    p.add_argument("--steps", type=int, default=41)

    p = sub.add_parser("hill-climb")
    p.add_argument("--start", default="[0,0]")
    p.add_argument("--step", type=float, default=0.05)
    p.add_argument("--max-iter", type=int, default=2000)

    p = sub.add_parser("counterexample")
    p.add_argument("--kind", choices=["even-primes", "monotone-sort", "triangle-inequality"],
                   default="even-primes")
    p.add_argument("--limit", type=int, default=100000)

    p = sub.add_parser("sort-benchmarks")
    p.add_argument("--n", type=int, default=2000)
    p.add_argument("--seed", type=int, default=0)

    args = parser.parse_args()
    out = {"op": args.op}
    try:
        if args.op == "benchmark":
            out["result"] = benchmark(lambda: sum(range(args.n)), repeat=5)
        elif args.op == "grid-search":
            bounds = json.loads(args.bounds)
            obj = lambda p: (p[0] - 3) ** 2 + (p[1] + 1) ** 2  # minimum at (3,-1)
            out["result"] = grid_search(obj, bounds, args.steps)
            out["expected_minimum_at"] = [3, -1]
        elif args.op == "hill-climb":
            start = json.loads(args.start)
            obj = lambda p: sum((p[i] - 1) ** 2 for i in range(len(p)))
            out["result"] = hill_climb(obj, start, args.step, args.max_iter)
            out["expected_minimum_at"] = [1] * len(start)
        elif args.op == "counterexample":
            if args.kind == "even-primes":
                # False conjecture under test: "every prime greater than 2 is even".
                # A counterexample is an odd prime (3 is one), so the search must find it.
                def is_prime(n):
                    if n < 2:
                        return False
                    for d in range(2, int(n ** 0.5) + 1):
                        if n % d == 0:
                            return False
                    return True
                space = (n for n in range(3, args.limit))
                out["conjecture"] = "every prime greater than 2 is even (FALSE)"
                out["result"] = search_counterexample(lambda n: is_prime(n) and n % 2 != 0, space)
            elif args.kind == "monotone-sort":
                rng = random.Random(0)
                space = ([rng.random() for _ in range(k)] for k in range(1, 50))
                out["conjecture"] = "sorting always yields a non-decreasing list"
                out["result"] = search_counterexample(
                    lambda a: any(sorted(a)[i] > sorted(a)[i + 1] for i in range(len(a) - 1)), space)
            else:
                def ok(a, b, c):
                    return a + b >= c and a + c >= b and b + c >= a
                space = ((i, j, k) for i in range(1, 30) for j in range(1, 30) for k in range(1, 30))
                out["conjecture"] = "triangle inequality holds for all positive ints (within range)"
                out["result"] = search_counterexample(lambda t: not ok(*t), space)
        elif args.op == "sort-benchmarks":
            out["result"] = sort_benchmarks(args.n, args.seed)
        print(json.dumps(out, indent=2, default=str))
        return 0
    except Exception as exc:
        print(json.dumps({**out, "error": str(exc)}, default=str), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
