#!/usr/bin/env python3
"""Statistical analysis and uncertainty estimation (pure Python, stdlib only).

Descriptive statistics, confidence intervals, Welch's t-test, chi-square
goodness-of-fit, least-squares linear regression with R^2, and bootstrap
uncertainty. Student-t critical values are computed by numerically
integrating the t PDF and inverting the CDF by bisection.
"""

import argparse
import json
import math
import random
import sys


def mean(xs):
    return sum(xs) / len(xs)


def variance(xs, ddof=1):
    m = mean(xs)
    return sum((x - m) ** 2 for x in xs) / (len(xs) - ddof)


def std(xs, ddof=1):
    return math.sqrt(variance(xs, ddof))


def standard_error(xs):
    return std(xs) / math.sqrt(len(xs))


def _t_pdf(t, df):
    c = math.exp(math.lgamma((df + 1) / 2) - math.lgamma(df / 2)) / math.sqrt(df * math.pi)
    return c * (1 + t * t / df) ** (-(df + 1) / 2)


def _simpson(f, a, b, n=2000):
    if n % 2:
        n += 1
    h = (b - a) / n
    s = f(a) + f(b)
    for i in range(1, n):
        s += (4 if i % 2 else 2) * f(a + i * h)
    return s * h / 3


def t_cdf(t, df):
    """CDF of Student's t via numerical integration of the PDF."""
    if t == 0:
        return 0.5
    val = _simpson(lambda u: _t_pdf(u, df), 0, abs(t))
    return 0.5 + val if t > 0 else 0.5 - val


def t_critical(confidence, df):
    """Two-sided critical value t* such that P(|T| <= t*) = confidence."""
    lo, hi = 0.0, 100.0
    target = 0.5 + confidence / 2
    for _ in range(200):
        mid = (lo + hi) / 2
        if t_cdf(mid, df) < target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def confidence_interval(xs, confidence=0.95):
    m = mean(xs)
    se = standard_error(xs)
    df = len(xs) - 1
    tcrit = t_critical(confidence, df) if df > 0 else 1.959964
    return {"mean": m, "se": se, "df": df, "t_critical": tcrit,
            "ci_lower": m - tcrit * se, "ci_upper": m + tcrit * se, "confidence": confidence}


def welch_t_test(a, b):
    """Two-sample Welch's t-test. Returns t, df, two-sided p-value (approx)."""
    na, nb = len(a), len(b)
    ma, mb = mean(a), mean(b)
    va, vb = variance(a), variance(b)
    se = math.sqrt(va / na + vb / nb)
    if se == 0:
        return {"t": 0.0, "df": na + nb - 2, "p": 1.0, "note": "zero variance"}
    t = (ma - mb) / se
    df = (va / na + vb / nb) ** 2 / ((va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1))
    p = 2 * (1 - t_cdf(abs(t), df))
    return {"t": t, "df": df, "p_value": p, "mean_a": ma, "mean_b": mb,
            "significant_at_0.05": p < 0.05}


def chi_square_gof(observed, expected):
    """Chi-square goodness of fit; p-value from chi-square survival function
    computed via the regularized upper incomplete gamma (series/continued fraction)."""
    stat = sum((o - e) ** 2 / e for o, e in zip(observed, expected) if e > 0)
    df = len(observed) - 1
    p = _chi2_sf(stat, df)
    return {"chi2": stat, "df": df, "p_value": p, "reject_at_0.05": p < 0.05}


def _gammaincc(a, x):
    """Regularized upper incomplete gamma Q(a, x)."""
    if x <= 0:
        return 1.0
    if x < a + 1:
        # series for P(a,x), return 1-P
        ap, term, total = a, 1.0 / a, 1.0 / a
        for _ in range(500):
            ap += 1
            term *= x / ap
            total += term
            if abs(term) < abs(total) * 1e-15:
                break
        p = total * math.exp(-x + a * math.log(x) - math.lgamma(a))
        return 1 - p
    # continued fraction for Q(a,x)
    tiny = 1e-300
    b, c = x + 1 - a, 1 / tiny
    d = 1 / b
    h = d
    for i in range(1, 500):
        an = -i * (i - a)
        b += 2
        d = an * d + b
        if abs(d) < tiny:
            d = tiny
        c = b + an / c
        if abs(c) < tiny:
            c = tiny
        d = 1 / d
        delta = d * c
        h *= delta
        if abs(delta - 1) < 1e-15:
            break
    return h * math.exp(-x + a * math.log(x) - math.lgamma(a))


def _chi2_sf(x, df):
    return _gammaincc(df / 2, x / 2)


def linear_regression(xs, ys):
    n = len(xs)
    mx, my = mean(xs), mean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    slope = sxy / sxx
    intercept = my - slope * mx
    ss_res = sum((y - (intercept + slope * x)) ** 2 for x, y in zip(xs, ys))
    ss_tot = sum((y - my) ** 2 for y in ys)
    r2 = 1 - ss_res / ss_tot if ss_tot else float("nan")
    return {"slope": slope, "intercept": intercept, "r_squared": r2, "n": n}


def bootstrap_ci(xs, stat_fn=mean, confidence=0.95, resamples=2000, seed=0):
    rng = random.Random(seed)
    stats = []
    for _ in range(resamples):
        sample = [xs[rng.randrange(len(xs))] for _ in range(len(xs))]
        stats.append(stat_fn(sample))
    stats.sort()
    alpha = 1 - confidence
    lo = stats[int(alpha / 2 * resamples)]
    hi = stats[min(int((1 - alpha / 2) * resamples), resamples - 1)]
    return {"stat": stat_fn(xs), "ci_lower": lo, "ci_upper": hi,
            "resamples": resamples, "seed": seed, "confidence": confidence}


def main():
    parser = argparse.ArgumentParser(description="Statistics and uncertainty (pure Python).")
    sub = parser.add_subparsers(dest="op", required=True)

    p = sub.add_parser("describe")
    p.add_argument("--data", required=True, help="JSON list of numbers")
    p.add_argument("--confidence", type=float, default=0.95)

    p = sub.add_parser("welch")
    p.add_argument("--a", required=True, help="JSON list")
    p.add_argument("--b", required=True, help="JSON list")

    p = sub.add_parser("chi2")
    p.add_argument("--observed", required=True, help="JSON list")
    p.add_argument("--expected", required=True, help="JSON list")

    p = sub.add_parser("regress")
    p.add_argument("--x", required=True, help="JSON list")
    p.add_argument("--y", required=True, help="JSON list")

    p = sub.add_parser("bootstrap")
    p.add_argument("--data", required=True, help="JSON list of numbers")
    p.add_argument("--resamples", type=int, default=2000)
    p.add_argument("--seed", type=int, default=0)

    args = parser.parse_args()
    out = {"op": args.op}
    try:
        if args.op == "describe":
            xs = json.loads(args.data)
            out["n"] = len(xs)
            out["mean"] = mean(xs)
            out["std"] = std(xs)
            out["sem"] = standard_error(xs)
            out["ci"] = confidence_interval(xs, args.confidence)
        elif args.op == "welch":
            out["result"] = welch_t_test(json.loads(args.a), json.loads(args.b))
        elif args.op == "chi2":
            out["result"] = chi_square_gof(json.loads(args.observed), json.loads(args.expected))
        elif args.op == "regress":
            out["result"] = linear_regression(json.loads(args.x), json.loads(args.y))
        elif args.op == "bootstrap":
            out["result"] = bootstrap_ci(json.loads(args.data), resamples=args.resamples, seed=args.seed)
        print(json.dumps(out, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({**out, "error": str(exc)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
