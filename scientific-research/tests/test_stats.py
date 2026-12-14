#!/usr/bin/env python3
import math
import unittest

import _helpers  # noqa: F401
import stats


class TestDescriptive(unittest.TestCase):
    def test_mean_std(self):
        xs = [2, 4, 4, 4, 5, 5, 7, 9]
        self.assertAlmostEqual(stats.mean(xs), 5.0)
        self.assertAlmostEqual(stats.std(xs), 2.138089935299395, places=9)

    def test_confidence_interval_contains_mean(self):
        xs = [5.1, 4.9, 5.3, 5.0, 5.2, 4.8, 5.1, 5.4, 4.9, 5.0]
        ci = stats.confidence_interval(xs, 0.95)
        self.assertLessEqual(ci["ci_lower"], ci["mean"])
        self.assertGreaterEqual(ci["ci_upper"], ci["mean"])
        self.assertGreater(ci["t_critical"], 1.9)

    def test_t_cdf_symmetric(self):
        self.assertAlmostEqual(stats.t_cdf(0, 10), 0.5)
        self.assertAlmostEqual(stats.t_cdf(2.0, 10) + stats.t_cdf(-2.0, 10), 1.0, places=9)

    def test_t_critical_df_large_approaches_normal(self):
        # for large df, two-sided 95% critical value -> 1.96
        self.assertAlmostEqual(stats.t_critical(0.95, 100000), 1.959964, places=3)


class TestHypothesisTests(unittest.TestCase):
    def test_welch_detects_difference(self):
        a = [5.1, 4.9, 5.3, 5.0, 5.2, 4.8, 5.1, 5.4, 4.9, 5.0]
        b = [4.2, 4.4, 4.1, 4.3, 4.0, 4.5, 4.2, 4.1, 4.3, 4.2]
        res = stats.welch_t_test(a, b)
        self.assertTrue(res["significant_at_0.05"])
        self.assertLess(res["p_value"], 0.001)

    def test_welch_no_difference(self):
        a = [1.0, 1.1, 0.9, 1.05, 0.95]
        b = [1.02, 0.98, 1.01, 1.0, 0.99]
        res = stats.welch_t_test(a, b)
        self.assertFalse(res["significant_at_0.05"])

    def test_chi2_uniform_dice(self):
        # fair die over 6000 rolls -> each face ~1000
        res = stats.chi_square_gof([1000, 1000, 1000, 1000, 1000, 1000], [1000] * 6)
        self.assertEqual(res["chi2"], 0.0)
        self.assertFalse(res["reject_at_0.05"])

    def test_chi2_biased_dice(self):
        res = stats.chi_square_gof([1200, 900, 1000, 1000, 950, 950], [1000] * 6)
        self.assertTrue(res["reject_at_0.05"])


class TestRegressionAndBootstrap(unittest.TestCase):
    def test_perfect_line(self):
        xs = [0, 1, 2, 3, 4]
        ys = [1 + 2 * x for x in xs]
        reg = stats.linear_regression(xs, ys)
        self.assertAlmostEqual(reg["slope"], 2.0)
        self.assertAlmostEqual(reg["intercept"], 1.0)
        self.assertAlmostEqual(reg["r_squared"], 1.0)

    def test_bootstrap_reproducible(self):
        xs = [3.1, 2.9, 3.0, 3.2, 2.8, 3.1, 3.0, 2.95, 3.05, 3.15]
        a = stats.bootstrap_ci(xs, resamples=500, seed=3)
        b = stats.bootstrap_ci(xs, resamples=500, seed=3)
        self.assertEqual(a, b)
        self.assertLessEqual(a["ci_lower"], a["stat"])
        self.assertGreaterEqual(a["ci_upper"], a["stat"])


if __name__ == "__main__":
    unittest.main()
