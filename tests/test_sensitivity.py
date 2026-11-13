"""Tests for the sensitivity checks in scripts/tradeoff_analysis.py (added after the
23 Oct 2026 review): the convex-hull curve, the 95% interval of the geometric mean
ratio, and the cross-fitted comparison (settings chosen on one latency run, measured
on the other). Expected values are worked out by hand in the comments.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import tradeoff_analysis as ta  # noqa: E402

EXP9 = ROOT / "results" / "exp9_fair_rerun"


def pts(*rows):
    """Points (recall, qps) with the setting name as index."""
    return pd.DataFrame([{"recall": r, "qps": q} for r, q in rows], index=[f"s{i}" for i in range(len(rows))])


class TestLowerHull(unittest.TestCase):
    # time per query: 1.0 ms at recall 0.90, 2.0 ms at 0.94, 2.5 ms at 0.98.
    # The line from the first to the last gives 1.75 ms at 0.94, so the middle
    # setting (2.0 ms) is beaten by mixing the other two.
    P = pts((0.90, 1000.0), (0.94, 500.0), (0.98, 400.0))

    def test_setting_above_the_line_is_dropped(self):
        self.assertEqual(list(ta.lower_hull(self.P).index), ["s0", "s2"])
        self.assertEqual(list(ta.frontier(self.P).index), ["s0", "s1", "s2"])

    def test_convex_curve_is_kept_whole(self):
        # 1.0, 1.2, 2.5 ms: the middle one is below the line (1.75 ms), so it stays
        p = pts((0.90, 1000.0), (0.94, 1000 / 1.2), (0.98, 400.0))
        self.assertEqual(list(ta.lower_hull(p).index), ["s0", "s1", "s2"])

    def test_flat_stretch_keeps_its_cheapest_end(self):
        # after smoothing two settings can have the same QPS: the lower-recall one must
        # stay, or the family would look unable to run cheaply at that recall
        p = pts((0.90, 500.0), (0.94, 500.0), (0.98, 400.0))
        h = ta.lower_hull(p)
        self.assertEqual(h.index[0], "s0")
        self.assertEqual(h.index[-1], "s2")

    def test_dominated_settings_never_appear(self):
        p = pts((0.90, 1000.0), (0.92, 300.0), (0.98, 400.0))     # s1 is slower AND less accurate than s2
        self.assertEqual(list(ta.lower_hull(p).index), ["s0", "s2"])

    def test_one_or_two_points(self):
        self.assertEqual(len(ta.lower_hull(pts((0.9, 100.0)))), 1)
        self.assertEqual(len(ta.lower_hull(pts((0.9, 100.0), (0.95, 50.0)))), 2)

    def test_qps_at_recall_with_and_without_hull(self):
        # target 0.95.  Neighbours: 0.94 (2.0 ms) -> 0.98 (2.5 ms), a quarter of the way: 2.125 ms
        q, kind = ta.qps_at_recall(self.P, 0.95)
        self.assertEqual(kind, "interp")
        self.assertAlmostEqual(q, 1000 / 2.125)
        # Hull: 0.90 (1.0 ms) -> 0.98 (2.5 ms), 5/8 of the way: 1.9375 ms
        q, kind = ta.qps_at_recall(self.P, 0.95, hull=True)
        self.assertEqual(kind, "interp")
        self.assertAlmostEqual(q, 1000 / 1.9375)

    def test_hull_never_slower_than_neighbours(self):
        rng = np.random.default_rng(3)
        for _ in range(200):
            n = int(rng.integers(2, 9))
            p = pts(*zip(np.sort(rng.uniform(0.6, 1.0, n)), np.sort(rng.uniform(100, 1000, n))[::-1]))
            t = float(rng.uniform(p.recall.min(), p.recall.max()))
            self.assertGreaterEqual(ta.qps_at_recall(p, t, hull=True)[0], ta.qps_at_recall(p, t)[0] - 1e-9)

    def test_bounds_are_the_same_with_hull(self):
        self.assertEqual(ta.qps_at_recall(self.P, 0.99, hull=True)[1], "not reached")
        q, kind = ta.qps_at_recall(self.P, 0.80, hull=True)
        self.assertEqual((q, kind), (1000.0, "at least"))


class TestLogRatioCi(unittest.TestCase):
    def test_matches_the_review_table(self):
        # Experiment 9, 2 shards, recall 0.95 (docs/REVIEW_2026-10-23.md section 1D): 0.91 [0.61, 1.36]
        gm, lo, hi = ta.log_ratio_ci([0.8071, 0.8593, 1.0951])
        self.assertAlmostEqual(gm, 0.9124, places=4)
        self.assertAlmostEqual(lo, 0.61, places=2)
        self.assertAlmostEqual(hi, 1.36, places=2)

    def test_by_hand(self):
        # logs of 0.5 and 2 are -ln2 and +ln2: mean 0, sd = ln2 * sqrt(2), t(df=1) = 12.706
        gm, lo, hi = ta.log_ratio_ci([0.5, 2.0])
        h = 12.7062 * np.log(2) * np.sqrt(2) / np.sqrt(2)
        self.assertAlmostEqual(gm, 1.0)
        self.assertAlmostEqual(np.log(lo), -h, places=3)
        self.assertAlmostEqual(np.log(hi), h, places=3)

    def test_identical_ratios_give_a_zero_width_interval(self):
        gm, lo, hi = ta.log_ratio_ci([1.2, 1.2, 1.2])
        self.assertAlmostEqual(gm, 1.2)
        self.assertAlmostEqual(lo, 1.2)
        self.assertAlmostEqual(hi, 1.2)

    def test_too_few_values(self):
        gm, lo, hi = ta.log_ratio_ci([1.3])
        self.assertAlmostEqual(gm, 1.3)
        self.assertTrue(np.isnan(lo) and np.isnan(hi))
        self.assertTrue(all(np.isnan(v) for v in ta.log_ratio_ci([])))


class TestPick(unittest.TestCase):
    P = pts((0.90, 1000.0), (0.98, 400.0))

    def test_between_two_settings(self):
        kind, lo, hi, w = ta._pick(self.P, 0.96)
        self.assertEqual((kind, lo, hi), ("interp", "s0", "s1"))
        self.assertAlmostEqual(w, 0.75)

    def test_exactly_on_a_setting(self):
        self.assertEqual(ta._pick(self.P, 0.98), ("interp", "s1", "s1", 0.0))
        self.assertEqual(ta._pick(self.P, 0.90), ("interp", "s0", "s0", 0.0))

    def test_bounds(self):
        self.assertEqual(ta._pick(self.P, 0.80), ("at least", "s0", "s0", 0.0))
        self.assertEqual(ta._pick(self.P, 0.99)[0], "not reached")
        self.assertEqual(ta._pick(self.P.iloc[:0], 0.9)[0], "no data")


def summary_rows(rounds=1):
    """One round = 2 latency runs. 2 shards; hash at efSearch 16 / 64, cluster at p = 1 / 2.

        setting          recall   mean ms, run 1   run 2
        hash ef16         0.94        2.0           2.2
        hash ef64         0.98        3.0           3.4
        cluster p=1       0.90        1.0           1.2
        cluster p=2       0.98        2.0           2.4
    Later rounds repeat the same numbers with every cluster time 10% lower per round."""
    rows = []
    for rnd in range(rounds):
        for run in (0, 1):
            f = 0.9 ** rnd
            for strategy, p, ef, recall, ms in (("hash", 2, 16, 0.94, (2.0, 2.2)), ("hash", 2, 64, 0.98, (3.0, 3.4)),
                                                ("cluster", 1, 64, 0.90, (1.0 * f, 1.2 * f)),
                                                ("cluster", 2, 64, 0.98, (2.0 * f, 2.4 * f))):
                rows.append({"strategy": strategy, "p": p, "N": 2, "size": 1000, "workload": "uniform",
                             "rep": 2 * rnd + run, "ef_search": ef, "replicate": 0.0,
                             "delay_ms": 0.0, "jitter_ms": 0.0, "recall_at_k": recall, "mean_ms": ms[run]})
    return pd.DataFrame(rows)


class TestCrossfitLatency(unittest.TestCase):
    def run_on(self, df, round_size=2, targets=(0.96,)):
        with tempfile.TemporaryDirectory() as d:
            df.to_csv(Path(d) / "summary.csv", index=False)
            return ta.crossfit_latency(Path(d), round_size, targets)

    def test_by_hand(self):
        # Target 0.96. hash mixes ef16 and ef64 half and half; cluster runs p=2 for 3/4 of queries.
        #   chosen on run 1, measured on run 2: hash 0.5*2.2 + 0.5*3.4 = 2.8 ms; cluster 0.25*1.2 + 0.75*2.4 = 2.1 ms
        #   chosen on run 2, measured on run 1: hash 0.5*2.0 + 0.5*3.0 = 2.5 ms; cluster 0.25*1.0 + 0.75*2.0 = 1.75 ms
        # ratios 2.8/2.1 and 2.5/1.75; the round's ratio is their geometric mean.
        t = self.run_on(summary_rows())
        self.assertEqual(len(t), 1)
        r = t.iloc[0]
        self.assertEqual((r.N, r.family, r.kind, r.notes), (2, "cluster", "exact", ""))
        self.assertEqual(len(r.ratios), 1)
        self.assertAlmostEqual(r.ratios[0], np.sqrt((2.8 / 2.1) * (2.5 / 1.75)))
        self.assertAlmostEqual(r.hash_recall, 0.96)
        self.assertAlmostEqual(r.family_recall, 0.96)

    def test_one_ratio_per_round(self):
        r = self.run_on(summary_rows(rounds=3)).iloc[0]
        base = np.sqrt((2.8 / 2.1) * (2.5 / 1.75))
        np.testing.assert_allclose(r.ratios, [base, base / 0.9, base / 0.81])

    def test_hash_only_a_bound(self):
        # target 0.92 is below hash's cheapest setting (0.94): its time is an upper bound,
        # so the ratio is an upper bound too
        r = self.run_on(summary_rows(), targets=(0.92,)).iloc[0]
        self.assertEqual(r.kind, "upper")
        self.assertAlmostEqual(r.hash_recall, 0.94)
        self.assertAlmostEqual(r.family_recall, 0.92)

    def test_target_not_reached(self):
        r = self.run_on(summary_rows(), targets=(0.99,)).iloc[0]
        self.assertEqual(r.ratios, [])
        self.assertIn("not reached", r.notes)

    def test_needs_two_runs_per_round(self):
        self.assertTrue(self.run_on(summary_rows(), round_size=1).empty)
        self.assertTrue(self.run_on(summary_rows().drop(columns="mean_ms")).empty)


@unittest.skipUnless((EXP9 / "summary.csv").exists() and (EXP9 / "runs").is_dir(),
                     "Experiment 9 results not present")
class TestSensitivityOnExp9(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.df = ta.load(EXP9, round_size=2)
        cls.sens = ta.sensitivity(cls.df, EXP9, 2)
        cls.tests = ta.paired_tests(cls.df)

    def row(self, n, target, family, method):
        s = self.sens
        r = s[(s.N == n) & np.isclose(s.target, target) & (s.family == family) & (s.method == method)]
        self.assertEqual(len(r), 1)
        return r.iloc[0]

    def test_columns_and_rows(self):
        self.assertEqual(list(self.sens.columns),
                         ["N", "target", "family", "method", "ratios", "geomean", "lo", "hi", "kind", "p",
                          "n", "notes", "hash_recall", "family_recall"])
        self.assertEqual(len(self.sens), 3 * 3 * 2 * 3)    # shard counts x targets x families x methods
        self.assertEqual(sorted(self.sens.method.unique()), ["crossfit", "hull", "reported"])

    def test_reported_rows_equal_the_reported_test(self):
        for t in self.tests.itertuples():
            r = self.row(t.N, t.target, t.family, "reported")
            np.testing.assert_allclose(r.ratios, t.ratios)
            self.assertEqual(r.kind, t.kind)
            if not np.isnan(t.p):
                self.assertAlmostEqual(r.p, t.p)

    def test_intervals_from_the_review(self):
        # docs/REVIEW_2026-10-23.md section 1D
        for n, tgt, gm, lo, hi in ((2, 0.95, 0.91, 0.61, 1.36), (2, 0.97, 0.88, 0.59, 1.31),
                                   (4, 0.95, 0.98, 0.87, 1.10), (4, 0.97, 0.96, 0.88, 1.06),
                                   (8, 0.97, 1.04, 0.70, 1.53)):
            r = self.row(n, tgt, "cluster", "reported")
            np.testing.assert_allclose([r.geomean, r.lo, r.hi], [gm, lo, hi], atol=0.006)

    def test_hull_results_from_the_review(self):
        # section 3.1: with the hull, 4 shards / 0.95 is 1.01x, 8 / 0.95 is <= 1.22x,
        # and replication at 4 / 0.95 is 1.16x
        self.assertAlmostEqual(self.row(4, 0.95, "cluster", "hull").geomean, 1.01, places=2)
        r = self.row(8, 0.95, "cluster", "hull")
        self.assertAlmostEqual(r.geomean, 1.22, places=2)
        self.assertEqual(r.kind, "upper")
        self.assertAlmostEqual(self.row(4, 0.95, "cluster+rep20%", "hull").geomean, 1.16, places=2)

    def test_crossfit_lands_on_the_target(self):
        cf = self.sens[(self.sens.method == "crossfit") & (self.sens.kind == "exact")]
        self.assertGreater(len(cf), 0)
        np.testing.assert_allclose(cf.hash_recall, cf.target, atol=0.005)
        np.testing.assert_allclose(cf.family_recall, cf.target, atol=0.005)
        self.assertTrue((cf.n == 3).all())

    def test_no_primary_comparison_is_significant_under_any_method(self):
        s = self.sens[(self.sens.family == "cluster") & self.sens.target.isin([0.95, 0.97])]
        self.assertEqual(len(s), 18)
        self.assertTrue((s.p.dropna() > 0.05).all())

    def test_hull_as_primary_analysis(self):
        """paired_tests(hull=True) - the primary analysis fixed for Experiment 10 - gives
        the hull ratios, and Holm-corrects the same six comparisons."""
        t = ta.paired_tests(self.df, hull=True)
        self.assertEqual(len(t), len(self.tests))
        for r in t.itertuples():
            np.testing.assert_allclose(r.ratios, self.row(r.N, r.target, r.family, "hull").ratios)
        prim = t[t.primary]
        self.assertEqual(list(zip(prim.N, prim.target)), [(n, x) for n in (2, 4, 8) for x in (0.95, 0.97)])
        self.assertTrue((prim.p_holm > 0.05).all())
        # the default is still the method Experiments 8 and 9 were reported with
        pd.testing.assert_frame_equal(ta.paired_tests(self.df, hull=False), self.tests)

    def test_hull_table_and_headings(self):
        plain = ta.exact_recall_table(self.df)
        hull = ta.exact_recall_table(self.df, hull=True)
        self.assertEqual(plain.shape, hull.shape)
        self.assertFalse(plain.equals(hull))
        t = ta.sensitivity_table(self.sens, hull=True)
        self.assertEqual(list(t.columns)[3:6], ["neighbouring settings", "convex hull (primary)",
                                                "cross-fitted latency"])

    def test_display_table(self):
        t = ta.sensitivity_table(self.sens)
        self.assertEqual(list(t.columns), ["N", "target", "family", "as reported", "convex hull",
                                           "cross-fitted latency", "recall reached (hash / family)"])
        self.assertEqual(len(t), 18)
        first = t[(t.N == 4) & (t.target == "0.95") & (t.family == "cluster")].iloc[0]
        self.assertEqual(first["as reported"], "0.98x [0.87, 1.10]")
        self.assertEqual(first["convex hull"], "1.01x [0.96, 1.06]")


if __name__ == "__main__":
    unittest.main()
