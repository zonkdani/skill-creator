#!/usr/bin/env python3
import math
import unittest

import _helpers  # noqa: F401
import numerics
import verify_results
import z3_verify


class TestZ3(unittest.TestCase):
    def test_commutativity_valid(self):
        res = z3_verify.verify_claim("x + y == y + x", ("x", "y"), "prove")
        if z3_verify.HAVE_Z3:
            self.assertEqual(res["status"], "valid")
        else:
            self.assertEqual(res["status"], "not-executed")

    def test_false_claim_invalid(self):
        res = z3_verify.verify_claim("x + 1 == x", ("x",), "prove")
        if z3_verify.HAVE_Z3:
            self.assertEqual(res["status"], "invalid")
            self.assertIn("countermodel", res)
        else:
            self.assertEqual(res["status"], "not-executed")

    def test_solve_witness(self):
        res = z3_verify.verify_claim("x * x == 4", ("x",), "solve")
        if z3_verify.HAVE_Z3:
            self.assertEqual(res["status"], "satisfiable")
            self.assertIn(res["witness"]["x"], ("2", "-2"))


@unittest.skipUnless(z3_verify.HAVE_Z3, "z3 not installed")
class TestZ3Installed(unittest.TestCase):
    def test_order_equivalence_valid(self):
        res = z3_verify.verify_claim("(x < y) == (y > x)", ("x", "y"), "prove")
        self.assertEqual(res["status"], "valid")

    def test_chained_comparison_semantics(self):
        # a < b == b means a<b AND b==b, which is satisfiable but not valid
        res = z3_verify.verify_claim("x < y == y", ("x", "y"), "prove")
        self.assertEqual(res["status"], "invalid")


class TestIndependentVerification(unittest.TestCase):
    def test_monte_carlo_verification_passes(self):
        recorded = numerics.monte_carlo_pi(100000, seed=0)
        v = verify_results.verify_monte_carlo(recorded)
        self.assertTrue(v["within_tolerance"])
        self.assertLess(v["z_score_vs_pi"], 5.0)

    def test_monte_carlo_detects_outlier(self):
        fake = {"estimate": 4.5, "n": 100000, "seed": 0}  # absurd estimate
        v = verify_results.verify_monte_carlo(fake)
        self.assertFalse(v["within_tolerance"])

    def test_rk4_verification(self):
        res = numerics.rk4_ode(numerics.exp_growth, [1.0], 0.0, 1.0, 2000)
        v = verify_results.verify_rk4_exp({"y": res["y"], "t1": 1.0, "steps": 2000, "abs_error": 0.0})
        self.assertTrue(v["within_tolerance"])
        self.assertAlmostEqual(v["exact"], math.e)


class TestCitationHallucinationDetection(unittest.TestCase):
    def test_flags_unverified_id(self):
        text = "As shown in 2103.12345 and also 1706.03762, the method works."
        res = verify_results.check_citation_in_text(text, ["1706.03762"])
        self.assertEqual(res["unverified_or_fabricated_candidates"], ["2103.12345"])

    def test_all_verified_passes(self):
        text = "See 1706.03762."
        res = verify_results.check_citation_in_text(text, ["1706.03762"])
        self.assertEqual(res["unverified_or_fabricated_candidates"], [])


if __name__ == "__main__":
    unittest.main()
