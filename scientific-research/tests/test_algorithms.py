#!/usr/bin/env python3
import unittest

import _helpers  # noqa: F401
import algorithms


class TestOptimization(unittest.TestCase):
    def test_grid_search_finds_minimum(self):
        obj = lambda p: (p[0] - 3) ** 2 + (p[1] + 1) ** 2
        res = algorithms.grid_search(obj, [(-5, 5), (-5, 5)], steps=41)
        self.assertAlmostEqual(res["best_x"][0], 3.0, places=6)
        self.assertAlmostEqual(res["best_x"][1], -1.0, places=6)
        self.assertAlmostEqual(res["best_value"], 0.0, places=12)

    def test_hill_climb_finds_minimum(self):
        obj = lambda p: (p[0] - 1) ** 2 + (p[1] - 1) ** 2
        res = algorithms.hill_climb(obj, [0.0, 0.0], step=0.01, max_iter=5000)
        self.assertAlmostEqual(res["best_x"][0], 1.0, places=2)
        self.assertAlmostEqual(res["best_x"][1], 1.0, places=2)


class TestCounterexampleSearch(unittest.TestCase):
    def test_falsifies_all_primes_even(self):
        def is_prime(n):
            if n < 2:
                return False
            for d in range(2, int(n ** 0.5) + 1):
                if n % d == 0:
                    return False
            return True
        res = algorithms.search_counterexample(lambda n: is_prime(n) and n % 2 != 0, range(3, 1000))
        self.assertTrue(res["found"])
        self.assertEqual(res["counterexample"], 3)

    def test_no_counterexample_when_property_holds(self):
        # every integer n satisfies n == n (trivially true) -> no counterexample
        res = algorithms.search_counterexample(lambda n: n != n, range(100))
        self.assertFalse(res["found"])
        self.assertEqual(res["searched"], 100)


class TestBenchmark(unittest.TestCase):
    def test_benchmark_runs(self):
        res = algorithms.benchmark(lambda: sum(range(1000)), repeat=3, number=2)
        self.assertEqual(res["repeat"], 3)
        self.assertGreaterEqual(res["mean"], res["min"])

    def test_sort_benchmarks(self):
        res = algorithms.sort_benchmarks(500, seed=0)
        self.assertIn("builtin", res)
        self.assertIn("mergesort", res)


if __name__ == "__main__":
    unittest.main()
