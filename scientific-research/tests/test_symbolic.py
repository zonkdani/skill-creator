#!/usr/bin/env python3
import unittest
from fractions import Fraction

import _helpers  # noqa: F401
import symbolic


class TestPurePythonEngine(unittest.TestCase):
    def test_diff_exact(self):
        # d/dx (3x^2 + 2x + 1) = 6x + 2
        p = [Fraction(1), Fraction(2), Fraction(3)]
        d = symbolic.poly_diff(p)
        self.assertEqual(d, [Fraction(2), Fraction(6)])

    def test_integrate_exact(self):
        # ∫(6x + 2) dx = 3x^2 + 2x
        p = [Fraction(2), Fraction(6)]
        i = symbolic.poly_integrate(p)
        self.assertEqual(i, [Fraction(0), Fraction(2), Fraction(3)])

    def test_diff_integrate_inverse(self):
        p = [Fraction(5), Fraction(-3), Fraction(7), Fraction(2)]
        self.assertEqual(symbolic.poly_diff(symbolic.poly_integrate(p))[1:], p[1:])

    def test_eval(self):
        p = [Fraction(1), Fraction(2), Fraction(3)]  # 3x^2+2x+1
        self.assertEqual(symbolic.poly_eval(p, Fraction(2)), Fraction(17))

    def test_poly_gcd(self):
        # gcd(x^2 - 1, x - 1) = x - 1
        a = [Fraction(-1), Fraction(0), Fraction(1)]
        b = [Fraction(-1), Fraction(1)]
        g = symbolic.poly_gcd(a, b)
        self.assertEqual(g, [Fraction(-1), Fraction(1)])

    def test_int_gcd(self):
        self.assertEqual(symbolic.int_gcd(54, 24), 6)
        self.assertEqual(symbolic.int_gcd(17, 5), 1)

    def test_quadratic_roots(self):
        # x^2 - 5x + 6 = 0 -> roots 2 and 3
        roots = sorted(symbolic.solve_quadratic(1, -5, 6))
        self.assertAlmostEqual(roots[0], 2.0)
        self.assertAlmostEqual(roots[1], 3.0)

    def test_quadratic_no_real_roots(self):
        with self.assertRaises(ValueError):
            symbolic.solve_quadratic(1, 0, 1)  # x^2 + 1 = 0

    def test_parse_poly(self):
        p = symbolic._parse_poly("1,2,3")
        self.assertEqual(p, [Fraction(1), Fraction(2), Fraction(3)])
        p2 = symbolic._parse_poly("3*x^2+2*x+1")
        self.assertEqual(p2, [Fraction(1), Fraction(2), Fraction(3)])


@unittest.skipUnless(symbolic.HAVE_SYMPY, "sympy not installed")
class TestSympyBackend(unittest.TestCase):
    def test_sympy_diff(self):
        self.assertEqual(symbolic.sympy_op("diff", "x**3"), "3*x**2")

    def test_sympy_solve(self):
        self.assertIn("2", symbolic.sympy_op("solve", "x**2 - 4"))

    def test_sympy_integrate(self):
        self.assertEqual(symbolic.sympy_op("integrate", "2*x"), "x**2")


if __name__ == "__main__":
    unittest.main()
