"""Pins the metric definitions in vecshard.metrics (recall, ground truth, latency, balance)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vecshard.metrics import (coeff_of_variation, exact_topk,  # noqa: E402
                              latency_summary, recall_at_k)


class TestRecallAtK(unittest.TestCase):
    """recall_at_k = share of the true top-k found in the first k returned ids."""

    def test_full_partial_and_zero_overlap(self):
        truth = np.array([1, 2, 3, 4])
        self.assertEqual(recall_at_k(np.array([4, 3, 2, 1]), truth), 1.0)
        self.assertEqual(recall_at_k(np.array([1, 9, 3, 8]), truth), 0.5)
        self.assertEqual(recall_at_k(np.array([7, 8, 9, 10]), truth), 0.0)

    def test_only_first_k_returned_ids_count(self):
        truth = np.array([1, 2])
        # id 2 sits beyond position k=2, so it does not count
        self.assertEqual(recall_at_k(np.array([1, 9, 2]), truth), 0.5)

    def test_fewer_results_than_k(self):
        self.assertEqual(recall_at_k(np.array([1]), np.array([1, 2, 3, 4])), 0.25)
        self.assertEqual(recall_at_k(np.array([], dtype=np.int64), np.array([1, 2])), 0.0)

    def test_duplicate_returned_ids_count_once(self):
        self.assertEqual(recall_at_k(np.array([1, 1, 1, 1]), np.array([1, 2, 3, 4])), 0.25)

    def test_empty_truth_is_perfect(self):
        self.assertEqual(recall_at_k(np.array([1, 2]), np.array([], dtype=np.int64)), 1.0)


class TestExactTopk(unittest.TestCase):
    """exact_topk returns true neighbour ids by inner product, best first, mapped through ids."""

    def setUp(self):
        self.corpus = np.array([[1.0, 0.0], [0.0, 1.0], [0.8, 0.6], [0.6, 0.8], [-1.0, 0.0]],
                               dtype=np.float32)
        self.queries = np.array([[1.0, 0.0], [0.0, 1.0], [-1.0, 0.0]], dtype=np.float32)

    def test_order_and_values(self):
        got = exact_topk(self.corpus, self.queries, 3)
        np.testing.assert_array_equal(got, [[0, 2, 3], [1, 3, 2], [4, 1, 3]])
        self.assertEqual(got.dtype, np.int64)
        self.assertEqual(got.shape, (3, 3))

    def test_custom_ids_are_returned(self):
        ids = np.array([100, 101, 102, 103, 104], dtype=np.int64)
        got = exact_topk(self.corpus, self.queries, 2, ids=ids)
        np.testing.assert_array_equal(got, [[100, 102], [101, 103], [104, 101]])

    def test_chunking_gives_same_answer(self):
        rng = np.random.default_rng(0)
        c = rng.standard_normal((300, 8)).astype(np.float32)
        q = rng.standard_normal((37, 8)).astype(np.float32)
        a = exact_topk(c, q, 5, chunk=256)
        b = exact_topk(c, q, 5, chunk=4)
        np.testing.assert_array_equal(a, b)
        brute = np.argsort(-(q @ c.T), axis=1)[:, :5]
        np.testing.assert_array_equal(a, brute)


class TestLatencySummary(unittest.TestCase):
    """latency_summary returns p50/p95/p99/mean (numpy linear percentiles), optionally prefixed."""

    def test_keys_and_values(self):
        out = latency_summary(np.arange(1, 101, dtype=float))
        self.assertEqual(list(out), ["p50_ms", "p95_ms", "p99_ms", "mean_ms"])
        self.assertAlmostEqual(out["p50_ms"], 50.5)
        self.assertAlmostEqual(out["p95_ms"], 95.05)
        self.assertAlmostEqual(out["p99_ms"], 99.01)
        self.assertAlmostEqual(out["mean_ms"], 50.5)
        for v in out.values():
            self.assertIsInstance(v, float)

    def test_prefix(self):
        out = latency_summary([2.0, 4.0], prefix="insert_")
        self.assertEqual(list(out), ["insert_p50_ms", "insert_p95_ms", "insert_p99_ms", "insert_mean_ms"])
        self.assertAlmostEqual(out["insert_p50_ms"], 3.0)

    def test_empty_gives_empty_dict(self):
        self.assertEqual(latency_summary([]), {})


class TestCoeffOfVariation(unittest.TestCase):
    """coeff_of_variation = population std / mean, and 0 when the mean is not positive."""

    def test_balanced_is_zero(self):
        self.assertEqual(coeff_of_variation([5, 5, 5, 5]), 0.0)

    def test_population_std_over_mean(self):
        # std (ddof=0) of [1, 3] is 1, mean 2
        self.assertAlmostEqual(coeff_of_variation([1, 3]), 0.5)
        self.assertAlmostEqual(coeff_of_variation([9848, 10152]), 0.0152)

    def test_zero_mean_is_zero(self):
        self.assertEqual(coeff_of_variation([0, 0, 0]), 0.0)
        self.assertIsInstance(coeff_of_variation([1, 3]), float)


if __name__ == "__main__":
    unittest.main()
