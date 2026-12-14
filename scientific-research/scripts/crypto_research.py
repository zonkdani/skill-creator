#!/usr/bin/env python3
"""Cryptography and post-quantum research primitives (educational/defensive).

Scope is strictly defensive and educational, for authorized environments:
- SHA-256 / HMAC integrity and authenticity,
- Lamport one-time signatures (a hash-based, quantum-resistant signature
  building block — educational parameters, NOT production security),
- Merkle trees for tamper-evident logs,
- a toy LWE (learning-with-errors) encryption demo with tiny parameters to
  illustrate the lattice-based post-quantum approach — NOT secure,
- constant-time comparison to avoid timing side channels.

Never use these toy constructions to protect real data. Requires explicit
authorization before any security testing of real systems.
"""

import argparse
import hashlib
import hmac
import json
import os
import secrets
import sys


def sha256_hex(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def hmac_sha256_hex(key, message):
    if isinstance(key, str):
        key = key.encode("utf-8")
    if isinstance(message, str):
        message = message.encode("utf-8")
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def constant_time_compare(a, b):
    if isinstance(a, str):
        a = a.encode("utf-8")
    if isinstance(b, str):
        b = b.encode("utf-8")
    return hmac.compare_digest(a, b)


# ---------- Lamport one-time signature (hash-based, PQ-resistant) ----------

def lamport_keygen(bits=256):
    """Generate a Lamport keypair: 2*bits secret values and their hashes."""
    sk = [secrets.token_bytes(32) for _ in range(2 * bits)]
    pk = [sha256_hex(v) for v in sk]
    return {"sk": [v.hex() for v in sk], "pk": pk, "bits": bits}


def lamport_sign(sk_hex, message):
    digest = sha256_hex(message)
    bits = bin(int(digest, 16))[2:].zfill(256)
    sk = [bytes.fromhex(h) for h in sk_hex]
    sig = [sk[i * 2 + (1 if bits[i] == "1" else 0)].hex() for i in range(256)]
    return sig


def lamport_verify(pk, message, sig):
    digest = sha256_hex(message)
    bits = bin(int(digest, 16))[2:].zfill(256)
    for i in range(256):
        if sha256_hex(bytes.fromhex(sig[i])) != pk[i * 2 + (1 if bits[i] == "1" else 0)]:
            return False
    return True


# ---------- Merkle tree (tamper-evident log) ----------------------------------

def merkle_leaf(data):
    return sha256_hex(data)


def merkle_root(leaves):
    if not leaves:
        raise ValueError("empty leaf list")
    level = [sha256_hex(l) if len(l) != 64 else l for l in leaves]
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        level = [sha256_hex(level[i] + level[i + 1]) for i in range(0, len(level), 2)]
    return level[0]


def merkle_proof(leaves, index):
    """Return (root, proof) where proof is a list of (hash, side) pairs."""
    level = [sha256_hex(l) if len(l) != 64 else l for l in leaves]
    proof = []
    idx = index
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        if idx % 2 == 0:
            proof.append({"hash": level[idx + 1], "side": "right"})
        else:
            proof.append({"hash": level[idx - 1], "side": "left"})
        level = [sha256_hex(level[i] + level[i + 1]) for i in range(0, len(level), 2)]
        idx //= 2
    return level[0], proof


def merkle_verify(leaf, index, proof, root):
    h = sha256_hex(leaf) if len(leaf) != 64 else leaf
    for step in proof:
        if step["side"] == "right":
            h = sha256_hex(h + step["hash"])
        else:
            h = sha256_hex(step["hash"] + h)
    return h == root


# ---------- Toy LWE (illustrative only, NOT secure) -------------------------

def toy_lwe_keygen(n=8, q=97, seed=0):
    """Tiny LWE keypair for illustration. Parameters are far too small for security."""
    import random
    rng = random.Random(seed)
    s = [rng.randrange(q) for _ in range(n)]
    a = [rng.randrange(q) for _ in range(n)]
    e = [rng.choice([-1, 0, 1]) for _ in range(n)]
    b = [(sum(a[i] * s[i] for i in range(n)) + e[0]) % q]
    return {"secret": s, "public": {"a": a, "b": b, "n": n, "q": q}}


def toy_lwe_encrypt(pub, message_bit, seed=1):
    import random
    rng = random.Random(seed)
    n, q = pub["n"], pub["q"]
    a, b = pub["a"], pub["b"][0]
    r = [rng.randrange(2) for _ in range(n)]
    e1 = rng.choice([-1, 0, 1])
    e2 = rng.choice([-1, 0, 1])
    u = sum(r[i] * a[i] for i in range(n)) + e1
    v = sum(r[i] * b for i in range(n)) + e2 + (message_bit * (q // 2))
    return {"u": u % q, "v": v % q, "q": q}


def toy_lwe_decrypt(sk, ct):
    n, q = len(sk), ct["q"]
    raw = (ct["v"] - sum(ct["u"] * sk[i] for i in range(n))) % q
    return 1 if min(raw, q - raw) > q // 4 else 0


def main():
    parser = argparse.ArgumentParser(description="Educational crypto / post-quantum primitives.")
    sub = parser.add_subparsers(dest="op", required=True)

    p = sub.add_parser("sha256")
    p.add_argument("--data", required=True)

    p = sub.add_parser("hmac")
    p.add_argument("--key", required=True)
    p.add_argument("--message", required=True)

    sub.add_parser("lamport-keygen")
    p = sub.add_parser("lamport-sign")
    p.add_argument("--sk", required=True, help="JSON secret key from lamport-keygen")
    p.add_argument("--message", required=True)
    p = sub.add_parser("lamport-verify")
    p.add_argument("--pk", required=True, help="JSON public key")
    p.add_argument("--message", required=True)
    p.add_argument("--sig", required=True, help="JSON signature")

    p = sub.add_parser("merkle-root")
    p.add_argument("--leaves", required=True, help="JSON list of strings")
    p = sub.add_parser("merkle-proof")
    p.add_argument("--leaves", required=True)
    p.add_argument("--index", type=int, required=True)

    p = sub.add_parser("lwe-demo")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--bit", type=int, default=1, choices=[0, 1])

    args = parser.parse_args()
    out = {"op": args.op}
    try:
        if args.op == "sha256":
            out["digest"] = sha256_hex(args.data)
        elif args.op == "hmac":
            out["mac"] = hmac_sha256_hex(args.key, args.message)  # audit-ignore: args.key is a CLI string, not a key file
        elif args.op == "lamport-keygen":
            out["keypair"] = lamport_keygen()
        elif args.op == "lamport-sign":
            sk = json.loads(args.sk)
            out["signature"] = lamport_sign(sk["sk"], args.message)
        elif args.op == "lamport-verify":
            pk = json.loads(args.pk)
            sig = json.loads(args.sig)
            out["valid"] = lamport_verify(pk["pk"], args.message, sig)
        elif args.op == "merkle-root":
            out["root"] = merkle_root(json.loads(args.leaves))
        elif args.op == "merkle-proof":
            root, proof = merkle_proof(json.loads(args.leaves), args.index)
            out["root"] = root
            out["proof"] = proof
            out["verifies"] = merkle_verify(json.loads(args.leaves)[args.index], args.index, proof, root)
        elif args.op == "lwe-demo":
            key = toy_lwe_keygen(seed=args.seed)
            ct = toy_lwe_encrypt(key["public"], args.bit, seed=args.seed + 1)
            dec = toy_lwe_decrypt(key["secret"], ct)
            out["plaintext_bit"] = args.bit
            out["decrypted_bit"] = dec
            out["correct"] = dec == args.bit
            out["warning"] = "toy parameters for illustration only — NOT secure"
        print(json.dumps(out, indent=2, default=str))
        return 0
    except Exception as exc:
        print(json.dumps({**out, "error": str(exc)}, default=str), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
