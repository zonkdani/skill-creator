#!/usr/bin/env python3
"""Run a reproducible experiment from a declarative JSON spec.

Spec schema: see assets/schemas/experiment.schema.json. Supported kinds:
monte-carlo-pi, rk4-exp, welch-t, regression, grid-search, counterexample,
lamport-sign-verify, merkle, lwe-demo, z3-prove.

The runner enforces the session budget, executes with fixed seeds, verifies
the result independently where possible, and records the outcome in the
append-only history. Stdlib only.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numerics
import stats as stats_mod
import algorithms
import crypto_research
import z3_verify
import research_session


def run_spec(spec):
    kind = spec["kind"]
    params = spec.get("params", {})
    if kind == "monte-carlo-pi":
        return {"kind": kind, "result": numerics.monte_carlo_pi(params.get("n", 100000), params.get("seed", 0)),
                "params": params}
    if kind == "rk4-exp":
        res = numerics.rk4_ode(numerics.exp_growth, [params.get("y0", 1.0)], 0.0,
                              params.get("t1", 1.0), params.get("steps", 1000))
        import math
        exact = params.get("y0", 1.0) * math.exp(params.get("t1", 1.0))
        res["exact"] = exact
        res["abs_error"] = abs(res["y"][0] - exact)
        return {"kind": kind, "result": res, "params": params}
    if kind == "welch-t":
        return {"kind": kind, "result": stats_mod.welch_t_test(params["a"], params["b"]), "params": params}
    if kind == "regression":
        return {"kind": kind, "result": stats_mod.linear_regression(params["x"], params["y"]), "params": params}
    if kind == "grid-search":
        bounds = params.get("bounds", [[-5, 5], [-5, 5]])
        target = params.get("target", [3, -1])
        obj = lambda p: sum((p[i] - target[i]) ** 2 for i in range(len(p)))
        return {"kind": kind, "result": algorithms.grid_search(obj, bounds, params.get("steps", 41)),
                "params": params, "target": target}
    if kind == "counterexample":
        ckind = params.get("kind", "even-primes")
        limit = params.get("limit", 100000)
        if ckind == "even-primes":
            def is_prime(n):
                if n < 2:
                    return False
                for d in range(2, int(n ** 0.5) + 1):
                    if n % d == 0:
                        return False
                return True
            space = range(3, limit)
            res = algorithms.search_counterexample(lambda n: is_prime(n) and n % 2 != 0, space)
        else:
            raise ValueError(f"unknown counterexample kind {ckind}")
        return {"kind": kind, "result": res, "params": params}
    if kind == "lamport-sign-verify":
        key = crypto_research.lamport_keygen()
        msg = params.get("message", "research")
        sig = crypto_research.lamport_sign(key["sk"], msg)
        valid = crypto_research.lamport_verify(key["pk"], msg, sig)
        tampered = crypto_research.lamport_verify(key["pk"], msg + "x", sig)
        return {"kind": kind, "result": {"valid": valid, "tampered_message_rejected": not tampered},
                "params": {"message": msg}}
    if kind == "merkle":
        leaves = params.get("leaves", ["a", "b", "c", "d"])
        root, proof = crypto_research.merkle_proof(leaves, 0)
        return {"kind": kind, "result": {"root": root, "proof_verifies": crypto_research.merkle_verify(leaves[0], 0, proof, root),
                                         "tampered_leaf_rejected": not crypto_research.merkle_verify("tampered", 0, proof, root)},
                "params": {"leaves": leaves}}
    if kind == "lwe-demo":
        key = crypto_research.toy_lwe_keygen(seed=params.get("seed", 0))
        bit = params.get("bit", 1)
        ct = crypto_research.toy_lwe_encrypt(key["public"], bit, seed=params.get("seed", 0) + 1)
        dec = crypto_research.toy_lwe_decrypt(key["secret"], ct)
        return {"kind": kind, "result": {"bit": bit, "decrypted": dec, "correct": dec == bit,
                                         "warning": "toy parameters, illustration only"},
                "params": params}
    if kind == "z3-prove":
        claim = params["claim"]
        res = z3_verify.verify_claim(claim, tuple(params.get("symbols", ["x", "y", "z"])), "prove")
        return {"kind": kind, "result": res, "params": params}
    raise ValueError(f"unknown experiment kind: {kind}")


def main():
    parser = argparse.ArgumentParser(description="Run a reproducible experiment spec and record it.")
    parser.add_argument("spec", help="Path to experiment JSON spec")
    parser.add_argument("--history", default=".research-history")
    args = parser.parse_args()

    with open(args.spec, encoding="utf-8") as fh:
        spec = json.load(fh)
    name = spec.get("name", os.path.splitext(os.path.basename(args.spec))[0])

    rc = research_session.cmd_budget_check(argparse.Namespace(history=args.history))
    if rc == 3:
        return 3

    try:
        outcome = run_spec(spec)
        status = "success"
    except Exception as exc:
        outcome = {"error": str(exc)}
        status = "failed"

    event = {"type": "record", "experiment": name, "status": status, "payload": outcome}
    research_session._append(args.history, event)
    if status == "success":
        session_path = os.path.join(args.history, research_session.SESSION_FILE)
        session = json.load(open(session_path, encoding="utf-8"))
        session["experiments_run"] = session.get("experiments_run", 0) + 1
        with open(session_path, "w", encoding="utf-8") as fh:
            json.dump(session, fh, indent=2)

    print(json.dumps({"experiment": name, "status": status, "outcome": outcome}, indent=2, default=str))
    return 0 if status == "success" else 1


if __name__ == "__main__":
    sys.exit(main())
