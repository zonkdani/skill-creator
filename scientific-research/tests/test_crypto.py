#!/usr/bin/env python3
import unittest

import _helpers  # noqa: F401
import crypto_research as cr


class TestHashes(unittest.TestCase):
    def test_sha256_known_vector(self):
        # NIST known answer: SHA-256("abc")
        self.assertEqual(
            cr.sha256_hex("abc"),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")

    def test_hmac_known_vector(self):
        # RFC 4231 test case 2
        mac = cr.hmac_sha256_hex("Jefe", "what do ya want for nothing?")
        self.assertEqual(
            mac,
            "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843")

    def test_constant_time_compare(self):
        self.assertTrue(cr.constant_time_compare("abc", "abc"))
        self.assertFalse(cr.constant_time_compare("abc", "abd"))


class TestLamport(unittest.TestCase):
    def test_sign_verify_roundtrip(self):
        key = cr.lamport_keygen()
        sig = cr.lamport_sign(key["sk"], "research message")
        self.assertTrue(cr.lamport_verify(key["pk"], "research message", sig))

    def test_tampered_message_rejected(self):
        key = cr.lamport_keygen()
        sig = cr.lamport_sign(key["sk"], "research message")
        self.assertFalse(cr.lamport_verify(key["pk"], "research message!", sig))

    def test_wrong_key_rejected(self):
        k1 = cr.lamport_keygen()
        k2 = cr.lamport_keygen()
        sig = cr.lamport_sign(k1["sk"], "msg")
        self.assertFalse(cr.lamport_verify(k2["pk"], "msg", sig))


class TestMerkle(unittest.TestCase):
    def test_proof_verifies(self):
        leaves = ["alpha", "beta", "gamma", "delta"]
        root, proof = cr.merkle_proof(leaves, 2)
        self.assertTrue(cr.merkle_verify(leaves[2], 2, proof, root))
        self.assertEqual(root, cr.merkle_root(leaves))

    def test_tampered_leaf_rejected(self):
        leaves = ["alpha", "beta", "gamma", "delta"]
        root, proof = cr.merkle_proof(leaves, 0)
        self.assertFalse(cr.merkle_verify("tampered", 0, proof, root))

    def test_root_changes_when_leaf_changes(self):
        r1 = cr.merkle_root(["a", "b"])
        r2 = cr.merkle_root(["a", "c"])
        self.assertNotEqual(r1, r2)


class TestToyLWE(unittest.TestCase):
    def test_roundtrip_bit1(self):
        key = cr.toy_lwe_keygen(seed=0)
        ct = cr.toy_lwe_encrypt(key["public"], 1, seed=1)
        self.assertEqual(cr.toy_lwe_decrypt(key["secret"], ct), 1)

    def test_roundtrip_bit0(self):
        key = cr.toy_lwe_keygen(seed=0)
        ct = cr.toy_lwe_encrypt(key["public"], 0, seed=1)
        self.assertEqual(cr.toy_lwe_decrypt(key["secret"], ct), 0)


if __name__ == "__main__":
    unittest.main()
