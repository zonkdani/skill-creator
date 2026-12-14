# Cryptography and Post-Quantum Research Guide (defensive scope)

## Scope rules
- Research is restricted to **defensive, educational, and authorized**
  environments. Obtain explicit authorization before testing any real
  system. Never exfiltrate keys, never attack third-party systems.
- The bundled primitives are educational: Lamport signatures and the toy LWE
  demo use parameters far too small for real security. Use them to study
  constructions, not to protect data.

## Post-quantum landscape
- **Hash-based signatures** (Lamport, Merkle, SPHINCS+): security rests on
  hash functions, believed quantum-resistant. `lamport-*` demonstrates the
  one-time signature construction and tamper rejection.
- **Lattice-based** (Kyber/ML-KEM, Dilithium/ML-DSA): LWE/SIS hardness.
  `lwe-demo` illustrates encrypt/decrypt with toy parameters.
- **Merkle trees**: tamper-evident logging; `merkle-proof` verifies inclusion
  and rejects modified leaves.

## Side-channel hygiene
- Always compare MACs/signatures with `hmac.compare_digest`
  (`constant_time_compare`), never `==`.

## Verification ideas
- Sign/verify round-trip must succeed; any message bit flip must fail.
- Merkle proof verifies for the true leaf and fails for a tampered leaf.
- LWE demo: decrypted bit equals plaintext bit for the toy parameters.
