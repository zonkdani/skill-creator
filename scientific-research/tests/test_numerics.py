#!/usr/bin/env python3
import math
import unittest

import _helpers  # noqa: F401
import numerics


class TestMonteCarlo(unittest.TestCase):
    def test_pi_estimate_within_tolerance(self):
        res = numerics.monte_carlo_pi(200000, seed=42)
        sigma = 4.0 / math.sqrt(200000)
        self.assertLess(abs(res["estimate"] - math.pi), 5 * sigma)

    def test_reproducible_same_seed(self):
        a = numerics.monte_carlo_pi(10000, seed=7)
        b = numerics.monte_carlo_pi(10000, seed=7)
        self.assertEqual(a["estimate"], b["estimate"])

    def test_different_seed_differs(self):
        a = numerics.monte_carlo_pi(10000, seed=1)
        b = numerics.monte_carlo_pi(10000, seed=2)
        self.assertNotEqual(a["estimate"], b["estimate"])


class TestRK4(unittest.TestCase):
    def test_exp_growth_matches_closed_form(self):
        res = numerics.rk4_ode(numerics.exp_growth, [1.0], 0.0, 1.0, 2000)
        self.assertAlmostEqual(res["y"][0], math.e, places=9)

    def test_logistic_bounded(self):
        res = numerics.rk4_ode(lambda t, y: numerics.logistic(t, y, k=2.0, cap=10.0),
                               [1.0], 0.0, 5.0, 5000)
        self.assertLess(res["y"][0], 10.0)
        self.assertGreater(res["y"][0], 1.0)


class TestCalculus(unittest.TestCase):
    def test_derivative(self):
        self.assertAlmostEqual(numerics.numerical_derivative(lambda x: x ** 3, 2.0), 12.0, places=4)

    def test_simpson_integral(self):
        # ∫0^1 x^2 dx = 1/3
        self.assertAlmostEqual(numerics.numerical_integral(lambda x: x * x, 0.0, 1.0, 1000), 1 / 3, places=10)

    def test_bisect_root(self):
        # root of x^3 - x - 2 is the plastic number ≈ 1.5213797068
        r = numerics.bisect(lambda x: x ** 3 - x - 2, 1.0, 2.0)
        self.assertAlmostEqual(r, 1.5213797068, places=9)

    def test_bisect_sign_error(self):
        with self.assertRaises(ValueError):
            numerics.bisect(lambda x: x * x + 1, -1.0, 1.0)


class TestLinearAlgebra(unittest.TestCase):
    def test_solve_linear(self):
        x = numerics.solve_linear([[2, 1], [1, 3]], [3, 5])
        self.assertAlmostEqual(x[0], 0.8)
        self.assertAlmostEqual(x[1], 1.4)

    def test_solve_linear_singular(self):
        with self.assertRaises(ValueError):
            numerics.solve_linear([[1, 2], [2, 4]], [1, 2])


class TestSafeEval(unittest.TestCase):
    def test_safe_eval_arithmetic(self):
        self.assertAlmostEqual(numerics.safe_eval("x**2 + 2*x + 1", 3.0), 16.0)
        self.assertAlmostEqual(numerics.safe_eval("sin(x)", 0.0), 0.0)

    def test_safe_eval_rejects_names(self):
        with self.assertRaises(ValueError):
            numerics.safe_eval("__import__('os')", 1.0)


if __name__ == "__main__":
    unittest.main()
