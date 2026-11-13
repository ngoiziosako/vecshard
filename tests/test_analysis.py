"""Pins scripts/tradeoff_analysis.py (analysis version 3): small statistics (t, bootstrap, Welch,
paired log-ratio test, Holm, PAV), labels, load() in run and ROUND mode, smoothed QPS,
Pareto frontier and 1/QPS interpolation, the tables, paired_tests(), findings wording,
completeness(), report() layout, the CLI, and the Experiment 8 numbers (golden + hand checks).

Expected numbers are worked out by hand in the comments or recomputed here with plain
numpy/scipy formulas (see harm() and welch_by_hand()), not by calling the function under test."""
from __future__ import annotations

import functools
import glob
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import tradeoff_analysis as ta  # noqa: E402

GOLDEN = Path(__file__).resolve().parent / "golden" / "exp8_fair_comparison.csv"
EXP8 = ROOT / "results" / "exp8_fair_comparison"


def t975(n):
    """Exact two-sided 95% t critical value for n values (df = n - 1)."""
    return float(stats.t.ppf(0.975, n - 1))


def welch_by_hand(a, b):
    """Welch's two-sided p-value from the textbook formulas (Welch-Satterthwaite df)."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    va, vb = a.var(ddof=1) / len(a), b.var(ddof=1) / len(b)
    t = (a.mean() - b.mean()) / np.sqrt(va + vb)
    df = (va + vb) ** 2 / (va ** 2 / (len(a) - 1) + vb ** 2 / (len(b) - 1))
    return float(2 * stats.t.sf(abs(t), df))


def harm(target, lo, hi):
    """QPS at `target` when the time per query (1/QPS) is linear in recall between the
    settings lo = (recall, qps) and hi = (recall, qps)."""
    (r0, q0), (r1, q1) = lo, hi
    w = (target - r0) / (r1 - r0)
    return 1.0 / ((1 - w) / q0 + w / q1)


def logp(ratios, alternative):
    """One-sample t-test on log ratios, from the t distribution directly."""
    lr = np.log(np.asarray(ratios, float))
    t = lr.mean() / (lr.std(ddof=1) / np.sqrt(len(lr)))
    df = len(lr) - 1
    if alternative == "less":
        return float(stats.t.cdf(t, df))
    if alternative == "greater":
        return float(stats.t.sf(t, df))
    return float(2 * stats.t.sf(abs(t), df))


# ------------------------------------------------------------------ run-mode fixture (Exp 8 format)
# One configuration per entry: two repeats each (p50/p99/qps per repeat, per-query recall per repeat).
# `queries` = query ids of each repeat's per-query file; None -> the file has no "query" column.
CONFIGS = [
    # query 0 and 1 appear in both repeats, query 4 twice in repeat 1: distinct-query values
    # (sorted by id) q0 (1.0+0.8)/2=0.9, q1 0.8, q2 0.9, q3 0.7, q4 (1.0+0.9)/2=0.95 -> mean 0.85
    # (pooling all 8 values would give 0.8625)
    dict(name="hash_p2_ef16", strategy="hash", p=2, ef=16, rep=0.0, margin=np.nan, nodes=2.0,
         p50=[1.0, 1.4], p99=[3.0, 3.4], qps=[400, 420],
         queries=[[0, 1, 2, 3], [0, 1, 4, 4]],
         recall=[[1.0, 0.8, 0.9, 0.7], [0.8, 0.8, 1.0, 0.9]]),
    # same 4 queries twice: [1.0, 1.0, 0.95, 0.95] -> 0.975
    dict(name="hash_p2_ef64", strategy="hash", p=2, ef=64, rep=0.0, margin=np.nan, nodes=2.0,
         p50=[1.5, 1.7], p99=[4.0, 4.0], qps=[300, 310], queries=[[0, 1, 2, 3]] * 2,
         recall=[[1.0, 1.0, 1.0, 0.9], [1.0, 1.0, 0.9, 1.0]]),
    # per-query files WITHOUT a query column: cannot de-duplicate -> 8 pooled values, mean 0.75
    dict(name="cluster_p1_ef64", strategy="cluster", p=1, ef=64, rep=0.0, margin=np.nan, nodes=1.0,
         p50=[0.5, 0.6], p99=[1.0, 1.2], qps=[900, 920], queries=None,
         recall=[[0.8, 0.6, 0.7, 0.9], [0.7, 0.8, 0.6, 0.9]]),
    # [1.0, 0.95, 0.95, 1.0] -> 0.975
    dict(name="cluster_p2_ef64", strategy="cluster", p=2, ef=64, rep=0.0, margin=np.nan, nodes=2.0,
         p50=[1.1, 1.3], p99=[2.0, 2.2], qps=[500, 520], queries=[[0, 1, 2, 3]] * 2,
         recall=[[1.0, 1.0, 0.9, 1.0], [1.0, 0.9, 1.0, 1.0]]),
    # [0.9, 0.95, 0.85, 1.0] -> 0.925
    dict(name="clusterrep20_p1_ef64", strategy="cluster", p=1, ef=64, rep=0.2, margin=np.nan,
         nodes=1.0, p50=[0.6, 0.7], p99=[1.5, 1.5], qps=[850, 870], queries=[[0, 1, 2, 3]] * 2,
         recall=[[0.9, 1.0, 0.9, 1.0], [0.9, 0.9, 0.8, 1.0]]),
    # no runs/*.csv for adaptive: load() falls back to the summary's recall_at_k column
    dict(name="adaptive_m0.05_ef64", strategy="adaptive", p=0, ef=64, rep=0.0, margin=0.05,
         nodes=1.5, p50=[0.8, 0.9], p99=[2.0, 2.0], qps=[600, 640], recall=None,
         recall_at_k=[0.92, 0.94]),
]
N, SIZE = 2, 1000


def write_folder(d: Path, configs=CONFIGS, noise_rows: bool = True) -> Path:
    """A tiny results folder in the Experiment 8 format (independent repeats, no rounds)."""
    (d / "runs").mkdir(parents=True)
    summ, tp = [], []
    for c in configs:
        for r in range(2):
            run = f"{c['name']}_n{N}_size{SIZE}_uniform_rep{r}"
            if c["recall"] is not None:
                cols = {"recall": c["recall"][r]}
                if c.get("queries") is not None:
                    cols = {"query": c["queries"][r], **cols}
                pd.DataFrame(cols).to_csv(d / "runs" / f"{run}.csv", index=False)
                rak = float(np.mean(c["recall"][r]))
            else:
                rak = c["recall_at_k"][r]
            summ.append(dict(run=run, strategy=c["strategy"], p=c["p"], N=N, size=SIZE,
                             workload="uniform", rep=r, ef_search=c["ef"], replicate=c["rep"],
                             margin=c["margin"], delay_ms=0.0, jitter_ms=0.0, p50_ms=c["p50"][r],
                             p99_ms=c["p99"][r], recall_at_k=rak, nodes_mean=c["nodes"]))
            for conc, q in ((1, c["qps"][r] / 3), (4, c["qps"][r])):
                tp.append(dict(strategy=c["strategy"], p=c["p"], N=N, size=SIZE, workload="uniform",
                               concurrency=conc, qps=q, ef_search=c["ef"], replicate=c["rep"],
                               tp_rep=r, delay_ms=0.0, jitter_ms=0.0, margin=c["margin"]))
    if noise_rows:
        # rows that must be ignored: another workload and an emulated network delay
        summ.append(dict(run="hash_p2_ef16_n2_size1000_skewed_rep0", strategy="hash", p=2, N=N,
                         size=SIZE, workload="skewed", rep=0, ef_search=16, replicate=0.0,
                         margin=np.nan, delay_ms=0.0, jitter_ms=0.0, p50_ms=50.0, p99_ms=90.0,
                         recall_at_k=0.0, nodes_mean=2.0))
        summ.append(dict(run="cluster_p1_ef64_n2_size1000_uniform_d5j0_rep0", strategy="cluster",
                         p=1, N=N, size=SIZE, workload="uniform", rep=0, ef_search=64,
                         replicate=0.0, margin=np.nan, delay_ms=5.0, jitter_ms=0.0, p50_ms=50.0,
                         p99_ms=90.0, recall_at_k=0.0, nodes_mean=1.0))
        tp.append(dict(strategy="hash", p=2, N=N, size=SIZE, workload="skewed", concurrency=4,
                       qps=99999, ef_search=16, replicate=0.0, tp_rep=0, delay_ms=0.0, jitter_ms=0.0,
                       margin=np.nan))
        tp.append(dict(strategy="cluster", p=1, N=N, size=SIZE, workload="uniform", concurrency=16,
                       qps=99999, ef_search=64, replicate=0.0, tp_rep=0, delay_ms=5.0, jitter_ms=0.0,
                       margin=np.nan))
    pd.DataFrame(summ).to_csv(d / "summary.csv", index=False)
    pd.DataFrame(tp).to_csv(d / "throughput.csv", index=False)
    pd.DataFrame([dict(strategy="hash", N=N, size=SIZE, replicate=0.0, stored_copies=1.0),
                  dict(strategy="cluster", N=N, size=SIZE, replicate=0.0, stored_copies=1.0),
                  dict(strategy="cluster", N=N, size=SIZE, replicate=0.2, stored_copies=1.2),
                  dict(strategy="adaptive", N=N, size=SIZE, replicate=0.0, stored_copies=1.0),
                  # decoys that _match_build must NOT pick for the N=2, size=1000 configurations
                  dict(strategy="cluster", N=4, size=SIZE, replicate=0.2, stored_copies=7.0),
                  dict(strategy="cluster", N=N, size=5000, replicate=0.2, stored_copies=7.0),
                  dict(strategy="hash", N=N, size=SIZE, replicate=0.2, stored_copies=7.0)]
                 ).to_csv(d / "build.csv", index=False)
    return d


def write_old_folder(d: Path, with_build: bool = True) -> Path:
    """A results folder from before ef_search / replicate / delay / workload columns existed."""
    d.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([
        dict(run="hash_p2_n2_size1000_rep0", strategy="hash", p=2, N=2, size=1000, p50_ms=2.0,
             p99_ms=5.0, recall_at_k=0.99, nodes_mean=2.0),
        dict(run="hash_p2_n2_size1000_rep1", strategy="hash", p=2, N=2, size=1000, p50_ms=2.2,
             p99_ms=5.4, recall_at_k=0.97, nodes_mean=2.0),
        dict(run="cluster_p1_n2_size1000_rep0", strategy="cluster", p=1, N=2, size=1000, p50_ms=1.0,
             p99_ms=2.0, recall_at_k=0.80, nodes_mean=1.0),
        dict(run="cluster_p2_n2_size1000_rep0", strategy="cluster", p=2, N=2, size=1000, p50_ms=1.8,
             p99_ms=4.0, recall_at_k=0.99, nodes_mean=2.0),
    ]).to_csv(d / "summary.csv", index=False)
    pd.DataFrame([
        dict(strategy="hash", p=2, N=2, size=1000, concurrency=4, qps=300.0),
        dict(strategy="hash", p=2, N=2, size=1000, concurrency=4, qps=320.0),
        dict(strategy="cluster", p=1, N=2, size=1000, concurrency=4, qps=900.0),
        dict(strategy="cluster", p=2, N=2, size=1000, concurrency=4, qps=450.0),
    ]).to_csv(d / "throughput.csv", index=False)
    if with_build:
        pd.DataFrame([dict(strategy="hash", N=2, size=1000, shard_sizes="500-500"),
                      dict(strategy="cluster", N=2, size=1000, shard_sizes="490-510")]
                     ).to_csv(d / "build.csv", index=False)
    return d


# ------------------------------------------------------------------ round-mode fixture (Exp 9 shape)
# 3 rounds of 2 latency repeats (rep 0..5, round_size=2); throughput tp_rep 0/2/4 (one value per
# round), except hash ef=16 (tp_rep 0..5, two values per round) and cluster p=1 ef=16, which only
# has rounds 0 and 1 (an incomplete configuration). Per round: recall (round mean), QPS (round mean).
H16, H64 = [1000.0, 1100.0, 900.0], [500.0, 550.0, 450.0]
C1R, C1 = [0.80, 0.81, 0.79], [2000.0, 2200.0, 1800.0]
C2, C3 = [860.0, 950.0, 770.0], [500.0, 420.0, 480.0]
R20 = [1500.0, 1600.0, 1400.0]
ROUND_CONFIGS = [
    # name, strategy, p, ef, replicate, recall per round, qps per round, rounds present
    ("hash_p2_ef16", "hash", 2, 16, 0.0, [0.92] * 3, H16, 3),
    ("hash_p2_ef64", "hash", 2, 64, 0.0, [1.0] * 3, H64, 3),
    ("cluster_p1_ef16", "cluster", 1, 16, 0.0, [0.70, 0.70], [2500.0, 2600.0], 2),
    ("cluster_p1_ef64", "cluster", 1, 64, 0.0, C1R, C1, 3),
    ("cluster_p2_ef64", "cluster", 2, 64, 0.0, [0.96] * 3, C2, 3),
    ("cluster_p3_ef64", "cluster", 3, 64, 0.0, [1.0] * 3, C3, 3),
    ("clusterrep20_p1_ef64", "cluster", 1, 64, 0.2, [0.96, 0.955, 0.965], R20, 3),
]
OFFSETS = [0.02, -0.02, 0.01, -0.01]       # per-query recall = round value + offset (mean = value)
HASH16_P50 = [1.0, 1.2, 1.4, 1.6, 0.9, 1.1]  # round means 1.1, 1.5, 1.0


def query_recall(v):
    return [1.0] * 4 if v == 1.0 else [v + o for o in OFFSETS]


def write_round_folder(d: Path) -> Path:
    (d / "runs").mkdir(parents=True)
    summ, tp = [], []
    for name, strat, p, ef, rep, rec, qps, nr in ROUND_CONFIGS:
        for r in range(2 * nr):
            rnd = r // 2
            run = f"{name}_n2_size1000_uniform_rep{r}"
            pd.DataFrame({"query": [0, 1, 2, 3], "recall": query_recall(rec[rnd])}).to_csv(
                d / "runs" / f"{run}.csv", index=False)
            p50 = HASH16_P50[r] if name == "hash_p2_ef16" else 1.0
            summ.append(dict(run=run, strategy=strat, p=p, N=2, size=1000, workload="uniform", rep=r,
                             ef_search=ef, replicate=rep, margin=np.nan, delay_ms=0.0, jitter_ms=0.0,
                             p50_ms=p50, p99_ms=2 * p50, recall_at_k=rec[rnd], nodes_mean=float(p)))
        for rnd in range(nr):
            values = ([(qps[rnd] - 10, 2 * rnd), (qps[rnd] + 10, 2 * rnd + 1)] if name == "hash_p2_ef16"
                      else [(qps[rnd], 2 * rnd)])
            for q, tr in values:
                for conc, qq in ((1, q / 4), (16, q)):
                    tp.append(dict(strategy=strat, p=p, N=2, size=1000, workload="uniform",
                                   concurrency=conc, qps=qq, ef_search=ef, replicate=rep, tp_rep=tr,
                                   delay_ms=0.0, jitter_ms=0.0, margin=np.nan))
    pd.DataFrame(summ).to_csv(d / "summary.csv", index=False)
    pd.DataFrame(tp).to_csv(d / "throughput.csv", index=False)
    pd.DataFrame([dict(strategy="hash", N=2, size=1000, replicate=0.0, stored_copies=1.0),
                  dict(strategy="cluster", N=2, size=1000, replicate=0.0, stored_copies=1.0),
                  dict(strategy="cluster", N=2, size=1000, replicate=0.2, stored_copies=1.2)]
                 ).to_csv(d / "build.csv", index=False)
    return d


@functools.lru_cache(maxsize=1)
def round_df():
    with tempfile.TemporaryDirectory() as d:
        return ta.load(write_round_folder(Path(d) / "r"), round_size=2)


def row(df, family, setting):
    r = df[(df.family == family) & (df.setting == setting)]
    assert len(r) == 1, (family, setting, len(r))
    return r.iloc[0]


# =================================================================== small statistics


class TestTValue(unittest.TestCase):
    """t_value: exact scipy t.ppf(0.975, n-1) for every n (no 1.96 fallback when scipy is there)."""

    def test_exact_for_any_n(self):
        for n in list(range(2, 41)) + [100, 1000]:
            self.assertEqual(ta.t_value(n), t975(n), n)
        self.assertAlmostEqual(ta.t_value(2), 12.706204736, places=9)
        self.assertAlmostEqual(ta.t_value(3), 4.302652730, places=9)
        self.assertAlmostEqual(ta.t_value(11), 2.228138852, places=9)   # was 1.96 in version 1
        self.assertGreater(ta.t_value(1000), 1.96)

    def test_table_only_used_without_scipy(self):
        self.assertEqual(ta.T95[2], 12.706)
        self.assertEqual(sorted(ta.T95), list(range(2, 11)))
        self.assertEqual(ta.TARGETS, (0.80, 0.90, 0.95, 0.99))
        self.assertEqual(ta.TEST_TARGETS, (0.90, 0.95, 0.97))
        self.assertEqual((ta.PRIMARY_FAMILY, ta.PRIMARY_TARGETS), ("cluster", (0.95, 0.97)))
        with mock.patch.object(ta, "_st", None):
            self.assertEqual(ta.t_value(5), 2.776)
            self.assertEqual(ta.t_value(11), 1.96)
            self.assertTrue(np.isnan(ta.welch_p([1, 2, 3], [4, 5, 6])))
            self.assertTrue(np.isnan(ta.paired_log_p([1.1, 1.2, 1.3])))


class TestTInterval(unittest.TestCase):
    """t_ci: mean with an exact-t 95% interval, lower bound clipped at 0."""

    def test_three_values_clipped_at_zero(self):
        m, lo, hi = ta.t_ci([1, 2, 3])
        self.assertEqual(m, 2.0)
        self.assertEqual(lo, 0.0)                   # 2 - 4.3027/sqrt(3) < 0 -> clipped
        self.assertAlmostEqual(hi, 2.0 + 4.302652729749462 / np.sqrt(3), places=12)

    def test_two_and_three_values(self):
        m, lo, hi = ta.t_ci([10, 12])
        self.assertEqual((m, lo), (11.0, 0.0))
        self.assertAlmostEqual(hi, 11 + 12.706204736174694, places=9)   # sd = sqrt(2), /sqrt(2)
        m, lo, hi = ta.t_ci([100, 101, 102])                             # sd = 1
        self.assertAlmostEqual(lo, 101 - 4.302652729749462 / np.sqrt(3), places=9)
        self.assertAlmostEqual(hi, 103.48413771175, places=9)

    def test_more_than_ten_values_use_exact_t(self):
        m, lo, hi = ta.t_ci(list(range(11)))
        sd = np.std(np.arange(11), ddof=1)
        self.assertAlmostEqual(lo, 5 - 2.228138851986274 * sd / np.sqrt(11), places=12)
        self.assertAlmostEqual(lo, 2.771861148013726, places=9)          # version 1 gave 3.04
        self.assertAlmostEqual(hi, 5 + 2.228138851986274 * sd / np.sqrt(11), places=12)

    def test_single_empty_and_nan(self):
        m, lo, hi = ta.t_ci([5])
        self.assertEqual(m, 5.0)
        self.assertTrue(np.isnan(lo) and np.isnan(hi))
        self.assertTrue(all(np.isnan(v) for v in ta.t_ci([])))
        self.assertTrue(all(np.isnan(v) for v in ta.t_ci([np.nan, np.nan])))
        m, lo, hi = ta.t_ci([np.nan, 4, 6])          # NaN dropped -> n=2
        self.assertEqual((m, lo), (5.0, 0.0))
        self.assertAlmostEqual(hi, 5 + 12.706204736174694, places=9)


class TestBootstrap(unittest.TestCase):
    """boot_mean_ci / boot_se: seeded bootstrap -> identical numbers every run."""

    def test_pinned_values(self):
        m, lo, hi = ta.boot_mean_ci([0, 1, 1, 0, 1, 1, 1, 0, 1, 1])
        self.assertAlmostEqual(m, 0.7, places=12)
        self.assertAlmostEqual(lo, 0.4, places=12)
        self.assertAlmostEqual(hi, 1.0, places=12)
        m, lo, hi = ta.boot_mean_ci([0.5, 0.7, 0.9, 1.0], n_boot=500, seed=3)
        self.assertAlmostEqual(m, 0.775, places=12)
        self.assertAlmostEqual(lo, 0.6, places=12)
        self.assertAlmostEqual(hi, 0.9631249999999993, places=12)

    def test_deterministic_and_seed_dependent(self):
        x = np.random.default_rng(1).random(200)
        self.assertEqual(ta.boot_mean_ci(x), ta.boot_mean_ci(x))
        self.assertNotEqual(ta.boot_mean_ci(x, seed=0)[1:], ta.boot_mean_ci(x, seed=1)[1:])
        self.assertEqual(ta.boot_se(x), ta.boot_se(x))
        self.assertNotEqual(ta.boot_se(x, seed=0), ta.boot_se(x, seed=1))

    def test_constant_and_tiny_input(self):
        self.assertEqual(ta.boot_mean_ci([0.5] * 7), (0.5, 0.5, 0.5))
        self.assertEqual(ta.boot_se([0.5] * 7), 0.0)
        self.assertEqual(ta.boot_se([0.5]), 0.0)
        self.assertEqual(ta.boot_se([]), 0.0)

    def test_boot_se_close_to_textbook_se(self):
        x = np.random.default_rng(7).normal(0.9, 0.05, 1000)
        se = x.std(ddof=1) / np.sqrt(len(x))
        self.assertAlmostEqual(ta.boot_se(x) / se, 1.0, delta=0.06)
        self.assertIsInstance(ta.boot_se(x), float)


class TestWelch(unittest.TestCase):
    """welch_p (still exported, no longer used by findings): two-sided Welch p-value."""

    def test_matches_textbook_formula(self):
        # [1,2,3] vs [4,5,6]: t = -3 / sqrt(1/3 + 1/3) = -3.674, df = 4 -> p = 0.0213
        self.assertAlmostEqual(ta.welch_p([1, 2, 3], [4, 5, 6]), 0.021311641128756713, places=12)
        for a, b in (([850, 870], [300, 310]), ([100, 120, 80], [200, 210, 190]),
                     ([1.0, 2.0, 4.0, 8.0], [3.0, 3.5]), ([5, 5, 5], [4, 6, 7])):
            self.assertAlmostEqual(ta.welch_p(a, b), welch_by_hand(a, b), places=12)

    def test_nan_cases(self):
        self.assertTrue(np.isnan(ta.welch_p([1.0], [2.0, 3.0])))
        self.assertTrue(np.isnan(ta.welch_p([1.0, np.nan], [2.0, 3.0])))
        self.assertTrue(np.isnan(ta.welch_p([5, 5, 5], [7, 7])))           # zero spread on both
        self.assertFalse(np.isnan(ta.welch_p([5, 5, 5], [6, 7])))
        self.assertAlmostEqual(ta.welch_p([10, 12, 15], [10, 12, 15]), 1.0, places=12)


class TestPairedLogP(unittest.TestCase):
    """paired_log_p: t-test on log ratios; identical ratios give 0 or 1; one-sided variants."""

    def test_matches_t_distribution(self):
        r = [1.10, 1.25, 1.05, 1.18]
        for alt in ("two-sided", "less", "greater"):
            self.assertAlmostEqual(ta.paired_log_p(r, alt), logp(r, alt), places=12)
        self.assertAlmostEqual(ta.paired_log_p(r), logp(r, "two-sided"), places=12)
        # ratios above 1: "greater" small, "less" large, and they add up to 1
        self.assertLess(ta.paired_log_p(r, "greater"), 0.05)
        self.assertAlmostEqual(ta.paired_log_p(r, "less") + ta.paired_log_p(r, "greater"), 1.0, places=12)
        # symmetric in ratio <-> 1/ratio for the two-sided test
        self.assertAlmostEqual(ta.paired_log_p(r), ta.paired_log_p([1 / x for x in r]), places=12)

    def test_identical_ratios(self):
        self.assertEqual(ta.paired_log_p([1.2] * 3), 0.0)
        self.assertEqual(ta.paired_log_p([1.2] * 3, "greater"), 0.0)
        self.assertEqual(ta.paired_log_p([1.2] * 3, "less"), 1.0)
        self.assertEqual(ta.paired_log_p([0.8] * 3, "less"), 0.0)
        self.assertEqual(ta.paired_log_p([0.8] * 3, "greater"), 1.0)
        for alt in ("two-sided", "less", "greater"):
            self.assertEqual(ta.paired_log_p([1.0] * 3, alt), 1.0)

    def test_too_few(self):
        self.assertTrue(np.isnan(ta.paired_log_p([1.3])))
        self.assertTrue(np.isnan(ta.paired_log_p([])))


class TestHolm(unittest.TestCase):
    """holm: step-down Holm-Bonferroni; NaNs stay NaN and do not count as tests."""

    def test_values(self):
        # sorted 0.01, 0.03, 0.04 -> 3*0.01 = 0.03, 2*0.03 = 0.06, max(0.06, 1*0.04) = 0.06
        np.testing.assert_allclose(ta.holm([0.01, 0.04, 0.03]), [0.03, 0.06, 0.06], atol=1e-15)
        np.testing.assert_allclose(ta.holm([0.5, 0.9]), [1.0, 1.0])          # capped at 1, monotone
        np.testing.assert_allclose(ta.holm([0.2]), [0.2])

    def test_nan(self):
        out = ta.holm([0.01, np.nan, 0.04])          # m = 2: 0.02, max(0.02, 0.04) = 0.04
        self.assertTrue(np.isnan(out[1]))
        np.testing.assert_allclose(out[[0, 2]], [0.02, 0.04], atol=1e-15)
        self.assertTrue(np.isnan(ta.holm([np.nan, np.nan])).all())
        self.assertEqual(len(ta.holm([])), 0)


class TestPav(unittest.TestCase):
    """pav_decreasing: closest non-increasing sequence (least squares), NaNs left in place."""

    def test_values(self):
        np.testing.assert_allclose(ta.pav_decreasing([3, 1, 2]), [3, 1.5, 1.5])
        np.testing.assert_allclose(ta.pav_decreasing([1, 2, 3]), [2, 2, 2])
        np.testing.assert_allclose(ta.pav_decreasing([5, 4, 4, 1]), [5, 4, 4, 1])
        # 4 < 6 pools to 5, then 5 < 7 pools all three to 17/3
        np.testing.assert_allclose(ta.pav_decreasing([4, 6, 7, 2]), [17 / 3] * 3 + [2])
        np.testing.assert_allclose(ta.pav_decreasing([7]), [7])
        self.assertEqual(len(ta.pav_decreasing([])), 0)

    def test_nan_skipped(self):
        out = ta.pav_decreasing([5, np.nan, 6, 1])   # non-NaN 5, 6, 1 -> 5.5, 5.5, 1
        self.assertTrue(np.isnan(out[1]))
        np.testing.assert_allclose(out[[0, 2, 3]], [5.5, 5.5, 1])
        self.assertTrue(np.isnan(ta.pav_decreasing([np.nan, np.nan])).all())

    def test_least_squares_against_brute_force(self):
        # For short sequences the best non-increasing fit is a step function whose levels
        # are block means; compare with scipy's general constrained optimiser.
        from scipy.optimize import minimize
        rng = np.random.default_rng(3)
        for _ in range(20):
            y = rng.normal(0, 1, 5)
            out = ta.pav_decreasing(y)
            self.assertTrue((np.diff(out) <= 1e-12).all())
            cons = [{"type": "ineq", "fun": (lambda z, i=i: z[i] - z[i + 1])} for i in range(4)]
            best = minimize(lambda z: ((z - y) ** 2).sum(), np.full(5, y.mean()), constraints=cons)
            self.assertAlmostEqual(((out - y) ** 2).sum(), best.fun, places=5)
            self.assertAlmostEqual(out.mean(), y.mean(), places=12)      # PAV keeps the mean


# =================================================================== labels and order


class TestLabels(unittest.TestCase):
    """family(), family_order(), style() and knob()."""

    def test_family(self):
        S = pd.Series
        self.assertEqual(ta.family(S(dict(strategy="hash", replicate=0.2))), "hash")
        self.assertEqual(ta.family(S(dict(strategy="adaptive", replicate=0.2))), "adaptive")
        self.assertEqual(ta.family(S(dict(strategy="cluster", replicate=0.0))), "cluster")
        self.assertEqual(ta.family(S(dict(strategy="cluster"))), "cluster")          # old format
        self.assertEqual(ta.family(S(dict(strategy="cluster", replicate=np.nan))), "cluster")
        self.assertEqual(ta.family(S(dict(strategy="cluster", replicate=0.1))), "cluster+rep10%")
        self.assertEqual(ta.family(S(dict(strategy="cluster", replicate=0.15))), "cluster+rep15%")
        self.assertEqual(ta.family(S(dict(strategy="cluster", replicate=0.333))), "cluster+rep33.3%")

    def test_family_order(self):
        got = ta.family_order(["adaptive", "cluster+rep100%", "cluster+rep10%", "hash",
                               "cluster+rep33.3%", "cluster", "cluster+rep5%", "hash"])
        self.assertEqual(got, ["hash", "cluster", "cluster+rep5%", "cluster+rep10%",
                               "cluster+rep33.3%", "cluster+rep100%", "adaptive"])
        self.assertEqual(ta.family_order(pd.Series(["adaptive", "cluster+rep20%"])),
                         ["cluster+rep20%", "adaptive"])
        self.assertEqual(ta.family_order([]), [])

    def test_style_fixed(self):
        for fam in ("hash", "cluster", "cluster+rep10%", "cluster+rep20%", "adaptive"):
            self.assertEqual(ta.style(fam), (ta.COLORS[fam], ta.MARKERS[fam]))
            self.assertEqual(ta.style(fam, ["cluster+rep5%", fam]), (ta.COLORS[fam], ta.MARKERS[fam]))
        fixed = set(zip(ta.COLORS.values(), ta.MARKERS.values()))
        self.assertFalse(fixed & set(ta.SPARE))                    # spares never clash with fixed

    def test_style_distinct_for_distinct_unknown_families(self):
        # (was an expected failure in v2: sum(ord) % 4 gave rep25% and rep30% the same look)
        fams = ["cluster+rep5%", "cluster+rep15%", "cluster+rep25%", "cluster+rep30%", "hash",
                "cluster+rep10%"]
        styles = {f: ta.style(f, fams) for f in fams}
        unknown = ["cluster+rep5%", "cluster+rep15%", "cluster+rep25%", "cluster+rep30%"]
        self.assertEqual(len({styles[f] for f in unknown}), 4)
        # spares handed out in display order (by replication share), fixed ones untouched
        self.assertEqual([styles[f] for f in unknown], ta.SPARE)
        self.assertEqual(styles["cluster+rep10%"], (ta.COLORS["cluster+rep10%"], "^"))
        # alone (or without `families`) a family gets the first spare; stable across calls
        self.assertEqual(ta.style("cluster+rep30%"), ta.SPARE[0])
        self.assertEqual(ta.style("cluster+rep30%", fams), ta.style("cluster+rep30%", fams[::-1]))
        # a 5th unknown family wraps around (documented limit: len(SPARE) of them)
        five = unknown + ["cluster+rep40%"]
        self.assertEqual(ta.style("cluster+rep40%", five), ta.SPARE[0])

    def test_knob(self):
        S = pd.Series
        h = S(dict(family="hash", ef_search=16.0, N=4.0, p=4, margin=np.nan))
        self.assertEqual(ta.knob(h, {"hash": True}), "ef=16")
        self.assertEqual(ta.knob(h, {"hash": False}), "all 4")
        self.assertEqual(ta.knob(h, {}), "all 4")
        self.assertEqual(ta.knob(h, {"cluster": True}), "all 4")      # only its own family counts
        a = S(dict(family="adaptive", margin=0.05, p=0, ef_search=32.0))
        self.assertEqual(ta.knob(a, {"adaptive": False}), "m=0.05")
        self.assertEqual(ta.knob(a, {"adaptive": True}), "m=0.05 ef=32")
        c = S(dict(family="cluster", p=2.0, ef_search=16.0))
        self.assertEqual(ta.knob(c, {"cluster": False, "hash": True}), "p=2")
        self.assertEqual(ta.knob(c, {"cluster": True}), "p=2 ef=16")
        r = S(dict(family="cluster+rep20%", p=1, ef_search=128))
        self.assertEqual(ta.knob(r, {"cluster": True}), "p=1")
        self.assertEqual(ta.knob(r, {"cluster+rep20%": True}), "p=1 ef=128")


# =================================================================== load(), run mode


class TestPerQueryRecall(unittest.TestCase):
    """_per_query_recall: one value per distinct query id, with two fallbacks."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        (self.d / "runs").mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def g(self, runs, recall_at_k=None):
        return pd.DataFrame(dict(run=runs, recall_at_k=recall_at_k or [0.5] * len(runs)))

    def write(self, name, **cols):
        pd.DataFrame(cols).to_csv(self.d / "runs" / f"{name}.csv", index=False)

    def test_distinct_queries_sorted_by_id(self):
        self.write("a", query=[7, 3, 7], recall=[1.0, 0.4, 0.8])
        self.write("b", query=[3, 9], recall=[0.6, 0.0])
        # q3: (0.4+0.6)/2 = 0.5, q7: (1.0+0.8)/2 = 0.9, q9: 0.0
        np.testing.assert_allclose(ta._per_query_recall(self.d, self.g(["a", "b"])), [0.5, 0.9, 0.0],
                                   atol=1e-15)

    def test_without_query_column_pools(self):
        self.write("a", recall=[1.0, 0.4])
        self.write("b", recall=[0.6])
        np.testing.assert_allclose(sorted(ta._per_query_recall(self.d, self.g(["a", "b"]))),
                                   [0.4, 0.6, 1.0])

    def test_without_files_uses_summary(self):
        np.testing.assert_allclose(ta._per_query_recall(self.d, self.g(["x", "y"], [0.91, 0.93])),
                                   [0.91, 0.93])

    def test_partly_missing_files_use_the_ones_present(self):
        self.write("a", query=[1, 2], recall=[1.0, 0.5])
        np.testing.assert_allclose(ta._per_query_recall(self.d, self.g(["a", "gone"])), [1.0, 0.5])

    def test_per_query_rounds(self):
        self.write("a", query=[1, 2], recall=[1.0, 0.5])
        self.write("b", recall=[0.3])
        g = pd.DataFrame(dict(run=["a", "b"], round=[0, 1]))
        q = ta._per_query(self.d, g)
        self.assertEqual(list(q.columns), ["round", "query", "recall"])
        self.assertEqual(list(q["round"]), [0, 0, 1])
        self.assertEqual(q["query"].nunique(), 3)                 # id-less row never collides
        self.assertIsNone(ta._per_query(self.d, pd.DataFrame(dict(run=["none"]))))


class TestMatchBuild(unittest.TestCase):
    """_match_build: stored copies matched on N, size, strategy AND replication share."""

    B = pd.DataFrame([dict(strategy="cluster", N=2, size=10, replicate=0.0, stored_copies=1.0),
                      dict(strategy="cluster", N=2, size=10, replicate=0.1, stored_copies=1.13),
                      dict(strategy="cluster", N=4, size=10, replicate=0.1, stored_copies=1.17),
                      dict(strategy="cluster", N=2, size=20, replicate=0.1, stored_copies=1.19),
                      dict(strategy="hash", N=2, size=10, replicate=0.0, stored_copies=1.0)])

    def key(self, **kw):
        k = dict(N=2, size=10, family="cluster+rep10%", replicate=0.1)
        k.update(kw)
        return k

    def test_matches_all_four(self):
        self.assertEqual(ta._match_build(self.B, self.key()), 1.13)
        self.assertEqual(ta._match_build(self.B, self.key(N=4)), 1.17)
        self.assertEqual(ta._match_build(self.B, self.key(size=20)), 1.19)
        self.assertEqual(ta._match_build(self.B, self.key(family="cluster", replicate=0.0)), 1.0)

    def test_fallbacks(self):
        self.assertAlmostEqual(ta._match_build(self.B, self.key(replicate=0.2,
                                                                family="cluster+rep20%")), 1.2)
        self.assertEqual(ta._match_build(self.B, self.key(family="adaptive", replicate=0.0)), 1.0)
        self.assertAlmostEqual(ta._match_build(None, self.key()), 1.1)
        self.assertAlmostEqual(ta._match_build(self.B.drop(columns="stored_copies"), self.key()), 1.1)
        no_rep = self.B[self.B.replicate == 0].drop(columns="replicate")
        self.assertEqual(ta._match_build(no_rep, self.key(family="hash", replicate=0.0)), 1.0)
        self.assertAlmostEqual(ta._match_build(no_rep, self.key()), 1.1)


class TestJoinSplit(unittest.TestCase):
    """_join / _split / _qps_values: the ";"-joined per-run and per-round columns."""

    def test_round_trip(self):
        self.assertEqual(ta._join([1234.56789, 2.5, np.nan, 3e-7]), "1234.57;2.5;;3e-07")
        np.testing.assert_array_equal(ta._split("1;2.5;;3e2"), [1.0, 2.5, np.nan, 300.0])
        self.assertEqual(len(ta._split("")), 0)
        self.assertEqual(len(ta._split(np.nan)), 0)

    def test_qps_values(self):
        np.testing.assert_array_equal(ta._qps_values(pd.Series(dict(qps=5.0, qps_runs="1;2.5"))),
                                      [1.0, 2.5])
        for s in (pd.Series(dict(qps=5.0)), pd.Series(dict(qps=5.0, qps_runs="")),
                  pd.Series(dict(qps=5.0, qps_runs=np.nan))):
            np.testing.assert_array_equal(ta._qps_values(s), [5.0])


LOAD_COLUMNS = ["N", "size", "family", "p", "ef_search", "replicate", "margin", "recall", "recall_lo",
                "recall_hi", "p50", "p50_lo", "p50_hi", "p99", "p99_lo", "p99_hi", "shards", "repeats",
                "rounds", "queries", "conc", "qps", "qps_lo", "qps_hi", "qps_runs", "stored_copies",
                "setting", "qps_m"]


class TestLoad(unittest.TestCase):
    """load() without rounds: one row per configuration with point estimates and 95% CIs."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.folder = write_folder(Path(cls.tmp.name) / "exp")
        cls.df = ta.load(cls.folder)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def row(self, family, setting):
        return row(self.df, family, setting)

    def test_columns_and_order(self):
        self.assertEqual(list(self.df.columns), LOAD_COLUMNS)
        self.assertEqual(list(zip(self.df.family, self.df.setting)), [
            ("adaptive", "m=0.05"), ("cluster", "p=1"), ("cluster", "p=2"),
            ("cluster+rep20%", "p=1"), ("hash", "ef=16"), ("hash", "ef=64")])
        self.assertEqual(list(self.df.index), list(range(6)))
        self.assertTrue((self.df.rounds == 1).all())
        # QPS already non-increasing in ef / p here, so smoothing changes nothing
        np.testing.assert_array_equal(self.df.qps_m, self.df.qps)

    def test_recall_one_value_per_distinct_query(self):
        r = self.row("hash", "ef=16")
        distinct = [0.9, 0.8, 0.9, 0.7, 0.95]          # q0..q4, see CONFIGS
        self.assertAlmostEqual(r.recall, 0.85, places=12)
        self.assertEqual(r.queries, 5)
        exp = ta.boot_mean_ci(distinct)
        self.assertAlmostEqual(r.recall_lo, exp[1], places=12)
        self.assertAlmostEqual(r.recall_hi, exp[2], places=12)
        self.assertEqual(r.repeats, 2)
        self.assertEqual(self.row("hash", "ef=64").queries, 4)

    def test_recall_pools_files_without_query_column(self):
        r = self.row("cluster", "p=1")
        self.assertAlmostEqual(r.recall, 0.75, places=12)
        self.assertEqual(r.queries, 8)

    def test_recall_falls_back_to_summary_without_run_files(self):
        r = self.row("adaptive", "m=0.05")
        self.assertAlmostEqual(r.recall, 0.93, places=12)
        self.assertEqual(r.queries, 2)
        self.assertAlmostEqual(r.margin, 0.05)
        self.assertAlmostEqual(r.qps, 620.0)
        self.assertEqual(r.qps_runs, "600;640")
        self.assertAlmostEqual(r.shards, 1.5)

    def test_latency_and_qps_intervals(self):
        r = self.row("hash", "ef=16")
        t2 = 12.706204736174694
        self.assertAlmostEqual(r.p50, 1.2, places=12)
        self.assertEqual(r.p50_lo, 0.0)
        self.assertAlmostEqual(r.p50_hi, 1.2 + t2 * np.std([1.0, 1.4], ddof=1) / np.sqrt(2), places=12)
        self.assertEqual(r.conc, 4)                       # highest concurrency measured
        self.assertAlmostEqual(r.qps, 410.0)
        self.assertAlmostEqual(r.qps_lo, 410 - t2 * 10, places=9)     # sd/sqrt(2) = 10
        self.assertAlmostEqual(r.qps_hi, 410 + t2 * 10, places=9)
        self.assertEqual(r.qps_runs, "400;420")           # the concurrency-4 values only
        r = self.row("hash", "ef=64")
        self.assertEqual((r.p99_lo, r.p99_hi), (4.0, 4.0))   # zero spread -> zero-width interval

    def test_filters_and_matching(self):
        self.assertEqual(len(self.df), 6)
        self.assertLess(self.df.qps.max(), 1000)
        self.assertGreater(self.df.recall.min(), 0.5)
        self.assertFalse(self.df.qps_runs.str.contains("99999").any())
        self.assertEqual(self.row("cluster", "p=1").qps_runs, "900;920")

    def test_replication_and_stored_copies(self):
        r = self.row("cluster+rep20%", "p=1")
        self.assertAlmostEqual(r.stored_copies, 1.2)      # decoy rows (7.0) not matched
        self.assertAlmostEqual(r.recall, 0.925, places=12)
        self.assertAlmostEqual(self.row("cluster", "p=2").stored_copies, 1.0)
        self.assertAlmostEqual(self.row("hash", "ef=64").stored_copies, 1.0)
        self.assertAlmostEqual(self.row("adaptive", "m=0.05").stored_copies, 1.0)

    def test_qps_m_smooths_noise(self):
        # hash ef=64 measured FASTER than ef=16: both become the mean (PAV), raw qps kept
        with tempfile.TemporaryDirectory() as d:
            cfgs = [dict(CONFIGS[0], qps=[400, 420]), dict(CONFIGS[1], qps=[440, 460])]
            df = ta.load(write_folder(Path(d) / "x", cfgs, noise_rows=False))
        np.testing.assert_allclose(df.qps, [410.0, 450.0])
        np.testing.assert_allclose(df.qps_m, [430.0, 430.0])

    def test_other_workload_and_missing(self):
        df = ta.load(self.folder, workload="skewed")
        self.assertEqual(len(df), 1)
        r = df.iloc[0]
        self.assertEqual((r.family, r.setting, r.recall, r.qps, r.qps_runs), ("hash", "all 2", 0.0,
                                                                              99999, "99999"))
        self.assertTrue(np.isnan(r.qps_lo))
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(ta.load(Path(d)))
            write_folder(Path(d) / "x")
            self.assertIsNone(ta.load(Path(d) / "x", workload="nonexistent"))

    def test_without_throughput(self):
        with tempfile.TemporaryDirectory() as d:
            folder = write_folder(Path(d) / "exp")
            (folder / "throughput.csv").unlink()
            df = ta.load(folder)
            self.assertIsNone(ta.report(folder, "t", [], "x.png"))
        for c in ("qps", "qps_runs", "qps_m", "conc"):
            self.assertNotIn(c, df.columns)
        # (was an expected failure in v2: the replication lines read b.qps and crashed)
        self.assertEqual(ta.findings(df), [])


class TestLoadEfSweep(unittest.TestCase):
    """A clustered family measured at several efSearch values gets " ef=N" labels (no collision)."""

    def test_labels_and_rows(self):
        def cfg(name, strategy, p, ef, qps, rep=0.0, margin=np.nan):
            return dict(name=name, strategy=strategy, p=p, ef=ef, rep=rep, margin=margin, nodes=1.0,
                        p50=[1.0, 1.0], p99=[2.0, 2.0], qps=qps, queries=[[0, 1]] * 2,
                        recall=[[0.9, 0.8]] * 2)
        configs = [cfg("hash_p2_ef64", "hash", 2, 64, [100, 110]),
                   cfg("cluster_p1_ef16", "cluster", 1, 16, [900, 910]),
                   cfg("cluster_p1_ef64", "cluster", 1, 64, [700, 710]),
                   cfg("cluster_p2_ef64", "cluster", 2, 64, [500, 510]),
                   cfg("clusterrep10_p1_ef64", "cluster", 1, 64, [650, 660], rep=0.1),
                   cfg("adaptive_m0.1_ef32", "adaptive", 0, 32, [300, 310], margin=0.1),
                   cfg("adaptive_m0.1_ef64", "adaptive", 0, 64, [200, 210], margin=0.1)]
        with tempfile.TemporaryDirectory() as d:
            df = ta.load(write_folder(Path(d) / "x", configs, noise_rows=False))
        self.assertEqual(sorted(zip(df.family, df.setting, df.qps)), [
            ("adaptive", "m=0.1 ef=32", 305.0), ("adaptive", "m=0.1 ef=64", 205.0),
            ("cluster", "p=1 ef=16", 905.0), ("cluster", "p=1 ef=64", 705.0),
            ("cluster", "p=2 ef=64", 505.0), ("cluster+rep10%", "p=1", 655.0), ("hash", "all 2", 105.0)])
        self.assertEqual(len(set(zip(df.family, df.setting))), len(df))
        self.assertAlmostEqual(row(df, "cluster+rep10%", "p=1").stored_copies, 1.1)


class TestLoadOldFormat(unittest.TestCase):
    """load() on folders without ef_search/replicate/delay/workload/rep columns, runs/ or build.csv."""

    def check(self, with_build):
        with tempfile.TemporaryDirectory() as d:
            df = ta.load(write_old_folder(Path(d) / "old", with_build))
        self.assertEqual(list(zip(df.family, df.setting)),
                         [("cluster", "p=1"), ("cluster", "p=2"), ("hash", "all 2")])
        self.assertTrue((df.ef_search == 64).all() and (df.replicate == 0.0).all())
        self.assertTrue((df.stored_copies == 1.0).all())
        h = df[df.family == "hash"].iloc[0]
        self.assertAlmostEqual(h.recall, 0.98, places=12)
        self.assertEqual((h.queries, h.qps_runs), (2, "300;320"))
        self.assertAlmostEqual(h.qps, 310.0)
        c1 = df[(df.family == "cluster") & (df.p == 1)].iloc[0]
        self.assertEqual(c1.repeats, 1)
        self.assertTrue(np.isnan(c1.qps_lo) and np.isnan(c1.p50_lo))
        self.assertTrue(df.margin.isna().all())

    def test_with_build_without_stored_copies(self):
        self.check(with_build=True)

    def test_without_build(self):
        self.check(with_build=False)

    def test_report_works_on_old_folder(self):
        with tempfile.TemporaryDirectory() as d:
            md = ta.report(write_old_folder(Path(d) / "old"), "Old", [], "old.png")
        self.assertIn("| 2 | >= 0.95 | all 2: 310 QPS (recall 0.980) | "
                      "p=2: 450 QPS (recall 0.990), 1.45x hash |", md)
        # exact table at 0.95: hash has one point (0.98) -> ">= 310"; cluster: 1/QPS interpolated
        # between p=1 (0.80, 900) and p=2 (0.99, 450) -> 502.9; 502.9/310 = 1.62, an upper bound
        c = harm(0.95, (0.80, 900), (0.99, 450))
        self.assertEqual(f"{c:,.0f} {c / 310:.2f}", "503 1.62")
        self.assertIn("| 2 | 0.95 | >= 310 | 503 (<= 1.62x hash) |", md)


# =================================================================== load(), round mode


class TestLoadRounds(unittest.TestCase):
    """load(round_size=2): the round is the unit (Experiment 9 design)."""

    def setUp(self):
        self.df = round_df()

    def test_columns_and_rows(self):
        self.assertEqual(list(self.df.columns), [
            "N", "size", "family", "p", "ef_search", "replicate", "margin", "recall", "recall_lo",
            "recall_hi", "p50", "p50_lo", "p50_hi", "p99", "p99_lo", "p99_hi", "shards", "repeats",
            "rounds", "queries", "conc", "qps_by_round", "qps", "qps_lo", "qps_hi", "qps_runs",
            "round_ids", "recall_by_round", "stored_copies", "setting", "qps_m"])
        self.assertEqual(list(zip(self.df.family, self.df.setting, self.df.rounds)), [
            ("cluster", "p=1 ef=16", 2), ("cluster", "p=1 ef=64", 3), ("cluster", "p=2 ef=64", 3),
            ("cluster", "p=3 ef=64", 3), ("cluster+rep20%", "p=1", 3),
            ("hash", "ef=16", 3), ("hash", "ef=64", 3)])

    def test_per_round_columns(self):
        r = row(self.df, "cluster", "p=1 ef=64")
        self.assertEqual(r.round_ids, "0;1;2")
        self.assertEqual(r.recall_by_round, "0.8;0.81;0.79")
        self.assertEqual(r.qps_by_round, "2000;2200;1800")
        self.assertEqual(r.qps_runs, "2000;2200;1800")       # round means are the QPS "runs"
        self.assertEqual((r.repeats, r.queries, r.conc), (6, 4, 16))
        r = row(self.df, "cluster", "p=1 ef=16")
        self.assertEqual((r.round_ids, r.recall_by_round, r.qps_by_round), ("0;1", "0.7;0.7", "2500;2600"))
        # hash ef=16 has two throughput values per round (+-10 around the round mean)
        self.assertEqual(row(self.df, "hash", "ef=16").qps_by_round, "1000;1100;900")

    def test_recall_interval_adds_between_round_variance(self):
        r = row(self.df, "cluster", "p=1 ef=64")
        r_means = np.array(C1R)
        # distinct queries 0..3, each averaged over the 3 rounds: mean(C1R) + offset
        per_query = np.array([np.mean([v + o for v in C1R]) for o in OFFSETS])
        se = np.sqrt(ta.boot_se(per_query) ** 2 + r_means.var(ddof=1) / 3)
        self.assertGreater(r_means.var(ddof=1) / 3, 0)
        self.assertAlmostEqual(r.recall, 0.80, places=12)
        self.assertAlmostEqual(r.recall_lo, 0.80 - 1.96 * se, places=12)
        self.assertAlmostEqual(r.recall_hi, 0.80 + 1.96 * se, places=12)
        # wider than the bootstrap alone
        self.assertGreater(r.recall_hi - r.recall_lo, 2 * 1.96 * ta.boot_se(per_query))
        # hash ef=64: recall 1.0 for every query in every round -> zero-width interval
        h = row(self.df, "hash", "ef=64")
        self.assertEqual((h.recall, h.recall_lo, h.recall_hi), (1.0, 1.0, 1.0))
        # recall point estimate = mean of the round means
        rep = row(self.df, "cluster+rep20%", "p=1")
        self.assertAlmostEqual(rep.recall, np.mean([0.96, 0.955, 0.965]), places=12)

    def test_latency_and_qps_use_round_means(self):
        r = row(self.df, "hash", "ef=16")
        exp = stats.t.ppf(0.975, 2) * np.std([1.1, 1.5, 1.0], ddof=1) / np.sqrt(3)
        self.assertAlmostEqual(r.p50, 1.2, places=12)
        self.assertAlmostEqual(r.p50_lo, 1.2 - exp, places=12)
        self.assertAlmostEqual(r.p50_hi, 1.2 + exp, places=12)
        self.assertAlmostEqual(r.p99, 2.4, places=12)
        self.assertAlmostEqual(r.qps, 1000.0, places=9)
        h = stats.t.ppf(0.975, 2) * np.std(H16, ddof=1) / np.sqrt(3)       # over 3 round means
        self.assertAlmostEqual(r.qps_lo, 1000 - h, places=9)
        self.assertAlmostEqual(r.qps_hi, 1000 + h, places=9)

    def test_stored_copies_and_qps_m(self):
        self.assertAlmostEqual(row(self.df, "cluster+rep20%", "p=1").stored_copies, 1.2)
        # pooled QPS is already non-increasing in p and ef: unchanged by smoothing
        np.testing.assert_allclose(self.df.qps_m, self.df.qps)

    def test_one_round_falls_back_to_runs(self):
        with tempfile.TemporaryDirectory() as d:
            folder = write_round_folder(Path(d) / "r")
            one = ta.load(folder, round_size=10)        # rep // 10 = 0 for every run
            plain = ta.load(folder)
        r1, r0 = row(one, "hash", "ef=16"), row(plain, "hash", "ef=16")
        self.assertEqual((r1.rounds, r1.round_ids), (1, "0"))
        for c in ("recall", "recall_lo", "recall_hi", "p50", "p50_lo", "p50_hi"):
            self.assertEqual(r1[c], r0[c], c)                       # same as run mode
        exp = ta.t_ci(HASH16_P50)
        self.assertAlmostEqual(r0.p50_lo, exp[1], places=12)
        # QPS: one round -> one value (no interval) in round mode; 6 values in run mode
        self.assertTrue(np.isnan(r1.qps_lo))
        self.assertEqual(len(r0.qps_runs.split(";")), 6)
        self.assertNotIn("round_ids", plain.columns)
        self.assertTrue((plain.rounds == 1).all())


class TestRoundPointsAndCompleteness(unittest.TestCase):
    """round_points(): long per-round table with per-round smoothing; completeness()."""

    def test_round_points(self):
        long = ta.round_points(round_df())
        self.assertEqual(len(long), 2 + 6 * 3)
        r = long[(long.family == "cluster") & (long.setting == "p=2 ef=64")].sort_values("round")
        np.testing.assert_allclose(r.recall, [0.96] * 3)
        np.testing.assert_allclose(r.qps, C2)
        self.assertTrue(ta.round_points(ta.load(write_folder(Path(self.tmp) / "x"))).empty)

    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.tmp = self._t.name

    def tearDown(self):
        self._t.cleanup()

    def test_smoothing_is_per_round(self):
        df = pd.DataFrame([dict(N=2, size=1, family="hash", p=2, ef_search=16, replicate=0.0,
                                setting="ef=16", round_ids="0;1", recall_by_round="0.9;0.9",
                                qps_by_round="100;100"),
                           dict(N=2, size=1, family="hash", p=2, ef_search=64, replicate=0.0,
                                setting="ef=64", round_ids="0;1", recall_by_round="1;1",
                                qps_by_round="120;50")])
        long = ta.round_points(df).sort_values(["round", "ef_search"])
        # round 0: 100 < 120 violates -> both 110; round 1 already fine
        np.testing.assert_allclose(long.qps_m, [110, 110, 100, 50])
        np.testing.assert_allclose(long.qps, [100, 120, 100, 50])

    def test_completeness(self):
        self.assertEqual(ta.completeness(round_df()),
                         ["- cluster p=1 ef=16 on 2 shards has 2 of 3 rounds"])
        self.assertEqual(ta.completeness(ta.load(write_folder(Path(self.tmp) / "x"))), [])


# =================================================================== smoothing, frontier, interpolation


class TestMonotoneQps(unittest.TestCase):
    """monotone_qps(): non-increasing in efSearch (hash) and in p and efSearch (cluster families)."""

    @staticmethod
    def df(rows):
        return pd.DataFrame([dict(N=n, size=1, family=f, p=p, ef_search=e, qps=q)
                             for n, f, p, e, q in rows])

    def test_hash_along_ef_per_n(self):
        d = self.df([(4, "hash", 4, 16, 423.5), (4, "hash", 4, 64, 354.9), (4, "hash", 4, 32, 343.9),
                     (4, "hash", 4, 128, 271.1), (8, "hash", 8, 16, 100.0), (8, "hash", 8, 32, 150.0)])
        q = ta.monotone_qps(d)
        # N=4: in ef order 423.5, 343.9, 354.9, 271.1 -> ef32/ef64 pooled to 349.4 (row order kept)
        np.testing.assert_allclose(q, [423.5, 349.4, 349.4, 271.1, 125.0, 125.0])
        self.assertEqual(list(q.index), list(d.index))

    def test_cluster_grid(self):
        # p x ef grid, values Q[p][ef]: p1 (100, 120), p2 (90, 60)
        # pass 1 (along p): fine; pass 2 (along ef at p=1): 100 < 120 -> 110, 110; pass 3 fine
        d = self.df([(2, "cluster", 1, 16, 100.0), (2, "cluster", 1, 64, 120.0),
                     (2, "cluster", 2, 16, 90.0), (2, "cluster", 2, 64, 60.0)])
        np.testing.assert_allclose(ta.monotone_qps(d), [110, 110, 90, 60])
        # along p at one ef: p1 100 < p2 130 -> 115, 115
        d = self.df([(2, "cluster", 1, 64, 100.0), (2, "cluster", 2, 64, 130.0),
                     (2, "cluster", 3, 64, 50.0)])
        np.testing.assert_allclose(ta.monotone_qps(d), [115, 115, 50])

    def test_result_is_monotone_on_random_grids(self):
        rng = np.random.default_rng(5)
        for _ in range(30):
            P, E = rng.integers(2, 5, 2)
            d = self.df([(2, "cluster+rep10%", p, 16 * 2 ** e, float(rng.normal(10, 3)))
                         for p in range(1, P + 1) for e in range(E)])
            g = d.assign(m=ta.monotone_qps(d)).pivot(index="p", columns="ef_search", values="m")
            self.assertTrue((np.diff(g.to_numpy(), axis=0) <= 1e-9).all())
            self.assertTrue((np.diff(g.to_numpy(), axis=1) <= 1e-9).all())

    def test_families_independent_adaptive_untouched_nan_kept(self):
        d = self.df([(2, "cluster", 1, 64, 100.0), (2, "cluster", 2, 64, 130.0),
                     (2, "cluster+rep20%", 1, 64, 50.0), (2, "cluster+rep20%", 2, 64, 70.0),
                     (2, "adaptive", 0, 16, 10.0), (2, "adaptive", 0, 64, 20.0),
                     (2, "hash", 2, 16, np.nan), (2, "hash", 2, 64, 30.0)])
        q = ta.monotone_qps(d)
        np.testing.assert_allclose(q[:6], [115, 115, 60, 60, 10, 20])
        self.assertTrue(np.isnan(q[6]))
        self.assertEqual(q[7], 30.0)
        # other column
        d["qps2"] = [1.0, 2.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0]
        np.testing.assert_allclose(ta.monotone_qps(d, "qps2")[:2], [1.5, 1.5])


def pts(*rows, col="qps"):
    """(recall, qps) pairs -> a points frame with a non-default index."""
    return pd.DataFrame([{"recall": r, col: q} for r, q in rows], index=[10 + i for i in range(len(rows))])


class TestFrontier(unittest.TestCase):
    """frontier(): settings no other setting beats on both recall and QPS, sorted by recall."""

    def test_single_point(self):
        f = ta.frontier(pts((0.9, 100.0)))
        self.assertEqual(list(zip(f.recall, f.qps)), [(0.9, 100.0)])
        self.assertEqual(list(f.index), [10])

    def test_dominated_points_excluded(self):
        p = pts((0.80, 1000.0), (0.85, 900.0), (0.84, 800.0), (0.90, 900.0), (0.95, 500.0),
                (0.70, 950.0), (0.95, 400.0))
        f = ta.frontier(p)
        # 11 (0.85, 900) ties 13 (0.90, 900) on QPS: ties stay on the curve (a flat stretch);
        # 12 (0.84, 800), 15 (0.70, 950) and 16 (0.95, 400) are strictly beaten and dropped.
        self.assertEqual(list(f.index), [10, 11, 13, 14])
        self.assertTrue((np.diff(f.recall) > 0).all() and (np.diff(f.qps) <= 0).all())

    def test_uses_qps_m_when_present_and_ignores_nan(self):
        p = pts((0.80, 1000.0), (0.90, 1100.0), (0.95, np.nan))
        p["qps_m"] = [1050.0, 1050.0, 400.0]
        self.assertEqual(list(ta.frontier(p).index), [10, 11, 12])       # smoothed: tie kept, 0.95 kept
        self.assertEqual(list(ta.frontier(p, "qps").index), [11])        # raw: NaN row ignored
        self.assertTrue(ta.frontier(pd.DataFrame(columns=["recall", "qps"])).empty)
        before = p.copy()
        ta.frontier(p)
        pd.testing.assert_frame_equal(p, before)


class TestQpsAtRecall(unittest.TestCase):
    """qps_at_recall(): interpolates the TIME per query (1/QPS) along the frontier."""

    def test_one_over_qps_interpolation(self):
        p = pts((0.80, 1000.0), (0.90, 600.0), (0.99, 100.0))
        q, k = ta.qps_at_recall(p, 0.85)
        # halfway: time 0.5/1000 + 0.5/600 -> 750 QPS (linear-in-QPS would give 800)
        self.assertAlmostEqual(q, 750.0, places=9)
        self.assertEqual(k, "interp")
        self.assertAlmostEqual(ta.qps_at_recall(p, 0.82)[0], harm(0.82, (0.8, 1000), (0.9, 600)), places=9)
        self.assertAlmostEqual(ta.qps_at_recall(p, 0.95)[0], harm(0.95, (0.9, 600), (0.99, 100)), places=9)
        self.assertAlmostEqual(ta.qps_at_recall(p, 0.95)[0], 1 / (4 / 9 / 600 + 5 / 9 / 100), places=9)

    def test_exact_hits_are_interp(self):
        p = pts((0.80, 1000.0), (0.90, 600.0), (0.99, 100.0))
        self.assertEqual(ta.qps_at_recall(p, 0.90), (600.0, "interp"))     # interior point
        self.assertEqual(ta.qps_at_recall(p, 0.99), (100.0, "interp"))     # best-recall point
        # cheapest point exactly on the target: exact, NOT "at least" (changed from v2)
        self.assertEqual(ta.qps_at_recall(p, 0.80), (1000.0, "interp"))
        self.assertEqual(ta.qps_at_recall(pts((0.95, 300.0)), 0.95), (300.0, "interp"))
        # within np.isclose tolerance counts as a hit
        self.assertEqual(ta.qps_at_recall(pts((0.9500001, 300.0), (0.99, 200.0)), 0.95),
                         (300.0, "interp"))

    def test_bounds_and_no_data(self):
        self.assertEqual(ta.qps_at_recall(pts((0.95, 300.0)), 0.90), (300.0, "at least"))
        self.assertEqual(ta.qps_at_recall(pts((0.92, 800.0), (0.97, 400.0), (0.99, 100.0)), 0.90),
                         (800.0, "at least"))
        for p in (pts((0.85, 300.0)), pts((0.70, 800.0), (0.85, 400.0))):
            q, k = ta.qps_at_recall(p, 0.90)
            self.assertTrue(np.isnan(q))
            self.assertEqual(k, "not reached")
        for p in (pd.DataFrame(columns=["recall", "qps"]), pts((0.95, np.nan), (0.99, np.nan))):
            q, k = ta.qps_at_recall(p, 0.90)
            self.assertTrue(np.isnan(q))
            self.assertEqual(k, "no data")

    def test_nan_rows_and_dominated_ignored(self):
        # the NaN-QPS point at 0.90 is ignored -> 0.90 is interpolated, not "not reached"
        p = pts((0.80, 1000.0), (0.95, np.nan), (1.0, 500.0))
        self.assertAlmostEqual(ta.qps_at_recall(p, 0.90)[0], harm(0.9, (0.8, 1000), (1.0, 500)), places=9)
        self.assertTrue(np.isnan(ta.qps_at_recall(pts((0.8, 1.0), (0.95, np.nan)), 0.9)[0]))
        # (0.88, 500) is dominated by (0.90, 900)
        p = pts((0.80, 1000.0), (0.88, 500.0), (0.90, 900.0))
        self.assertAlmostEqual(ta.qps_at_recall(p, 0.85)[0], harm(0.85, (0.8, 1000), (0.9, 900)), places=9)

    def test_uses_qps_m(self):
        p = pts((0.80, 1000.0), (1.0, 800.0))
        p["qps_m"] = [900.0, 450.0]
        self.assertAlmostEqual(ta.qps_at_recall(p, 0.9)[0], harm(0.9, (0.8, 900), (1.0, 450)), places=9)
        self.assertAlmostEqual(ta.qps_at_recall(p, 0.9, "qps")[0], harm(0.9, (0.8, 1000), (1.0, 800)),
                               places=9)

    # FIXED BUG (regression test; frontier() used `if r[col] > best` + qps_at_recall "at least"):
    # after PAV smoothing, two neighbouring settings often have EQUAL qps_m. frontier() then drops
    # the cheaper (lower-recall) one as weakly dominated, so a target between the two looks as if
    # "even the cheapest setting is above the target" and is reported as a lower bound, although
    # the curve is flat there and the QPS at the target is known exactly. In paired_tests() one
    # such round turns the whole comparison into kind "upper" (one-sided, "only a hash win could
    # be shown"). Seen in results/_fake9 (N=4, round 0: hash ef=16 (0.9389) and ef=32 (0.9649)
    # both smoothed to 368.19 -> 0.95 reported "at least"; N=4 0.95 and N=2 0.95/0.97 primary
    # tests became "upper"). Expected: (368.19, "interp"). Actual: (368.19, "at least").
    def test_flat_smoothed_segment_is_exact(self):
        p = pts((0.9389, 367.8), (0.9649, 368.6), (0.9798, 324.1))
        p["qps_m"] = [368.2, 368.2, 324.1]
        q, k = ta.qps_at_recall(p, 0.95)
        self.assertAlmostEqual(q, 368.2, places=9)
        self.assertEqual(k, "interp")

    def test_flat_smoothed_segment_in_exact_table(self):
        # same bug, as the table shows it: hash smoothed to 80 at both 0.90 and 1.0 -> "80" at 0.95
        df = pd.DataFrame(dict(N=2, size=1, family="hash", recall=[0.90, 1.0], qps=[70.0, 90.0],
                               qps_m=[80.0, 80.0]))
        self.assertEqual(ta.exact_recall_table(df, targets=(0.95,)).hash.iloc[0], "80")   # got ">= 80"


class TestRatioCell(unittest.TestCase):
    def test_markers(self):
        self.assertEqual(ta._ratio_cell(150.0, "interp", 100.0, "interp"), "1.50x hash")
        self.assertEqual(ta._ratio_cell(150.0, "interp", 100.0, "at least"), "<= 1.50x hash")
        self.assertEqual(ta._ratio_cell(150.0, "at least", 100.0, "interp"), ">= 1.50x hash")
        self.assertEqual(ta._ratio_cell(150.0, "at least", 100.0, "at least"),
                         "?x hash, both are lower bounds")


# =================================================================== tables


class TestEqualRecall(unittest.TestCase):
    """equal_recall(): DESCRIPTIVE fastest measured setting of each family that reaches a target."""

    def test_table(self):
        with tempfile.TemporaryDirectory() as d:
            t = ta.equal_recall(ta.load(write_folder(Path(d) / "exp")))
        self.assertEqual(list(t.columns), ["N", "target", "hash", "cluster", "cluster+rep20%", "adaptive"])
        # ratios: 510/410 = 1.244, 860/410 = 2.098, 620/410 = 1.512, 510/305 = 1.672, 860/305 = 2.820
        self.assertEqual(t.to_dict("records"), [
            {"N": 2, "target": ">= 0.80", "hash": "ef=16: 410 QPS (recall 0.850)",
             "cluster": "p=2: 510 QPS (recall 0.975), 1.24x hash",
             "cluster+rep20%": "p=1: 860 QPS (recall 0.925), 2.10x hash",
             "adaptive": "m=0.05: 620 QPS (recall 0.930), 1.51x hash"},
            {"N": 2, "target": ">= 0.90", "hash": "ef=64: 305 QPS (recall 0.975)",
             "cluster": "p=2: 510 QPS (recall 0.975), 1.67x hash",
             "cluster+rep20%": "p=1: 860 QPS (recall 0.925), 2.82x hash",
             "adaptive": "m=0.05: 620 QPS (recall 0.930), 2.03x hash"},
            {"N": 2, "target": ">= 0.95", "hash": "ef=64: 305 QPS (recall 0.975)",
             "cluster": "p=2: 510 QPS (recall 0.975), 1.67x hash", "cluster+rep20%": "not reached",
             "adaptive": "not reached"},
            {"N": 2, "target": ">= 0.99", "hash": "not reached", "cluster": "not reached",
             "cluster+rep20%": "not reached", "adaptive": "not reached"},
        ])

    def test_nan_qps_skipped_no_hash_and_separator(self):
        df = pd.DataFrame(dict(N=[4] * 4, size=[10] * 4, family=["hash", "cluster", "cluster", "cluster"],
                               setting=["ef=16", "p=1", "p=4", "p=8"], recall=[0.85, 0.80, 0.97, 0.99],
                               qps=[300.0, 1186.06, 250.0, np.nan]))
        self.assertEqual(ta.equal_recall(df, targets=(0.80, 0.90, 0.99)).to_dict("records"), [
            {"N": 4, "target": ">= 0.80", "hash": "ef=16: 300 QPS (recall 0.850)",
             "cluster": "p=1: 1,186 QPS (recall 0.800), 3.95x hash"},
            {"N": 4, "target": ">= 0.90", "hash": "not reached", "cluster": "p=4: 250 QPS (recall 0.970)"},
            {"N": 4, "target": ">= 0.99", "hash": "not reached", "cluster": "not reached"},
        ])
        df = pd.DataFrame(dict(N=[2], size=[1], family=["cluster"], setting=["p=1"], recall=[0.9],
                               qps=[100.0]))
        self.assertEqual(ta.equal_recall(df, targets=(0.5,)).to_dict("records"),
                         [{"N": 2, "target": ">= 0.50", "cluster": "p=1: 100 QPS (recall 0.900)"}])


class TestExactRecallTable(unittest.TestCase):
    """exact_recall_table(): QPS at exactly the target (smoothed, 1/QPS) with bound markers."""

    @staticmethod
    def df(rows):
        return pd.DataFrame([dict(N=n, size=1, family=f, recall=r, qps=q) for n, f, r, q in rows])

    def test_fixture_folder(self):
        with tempfile.TemporaryDirectory() as d:
            t = ta.exact_recall_table(ta.load(write_folder(Path(d) / "exp")))
        # hash frontier (0.85, 410), (0.975, 305); cluster (0.75, 910), (0.975, 510);
        # rep20 single point (0.925, 860); adaptive single point (0.93, 620).
        H, C = ((0.85, 410), (0.975, 305)), ((0.75, 910), (0.975, 510))
        c80 = harm(0.80, *C)
        h90, c90 = harm(0.90, *H), harm(0.90, *C)
        h95, c95 = harm(0.95, *H), harm(0.95, *C)
        self.assertEqual(f"{c80:.0f} {c80 / 410:.2f}", "775 1.89")
        self.assertEqual(f"{h90:.0f} {c90:.0f} {c90 / h90:.2f} {860 / h90:.2f} {620 / h90:.2f}",
                         "360 598 1.66 2.39 1.72")
        self.assertEqual(f"{h95:.0f} {c95:.0f} {c95 / h95:.2f}", "321 536 1.67")
        self.assertEqual(t.to_dict("records"), [
            {"N": 2, "target": "0.80", "hash": ">= 410", "cluster": "775 (<= 1.89x hash)",
             "cluster+rep20%": ">= 860 (?x hash, both are lower bounds)",
             "adaptive": ">= 620 (?x hash, both are lower bounds)"},
            {"N": 2, "target": "0.90", "hash": "360", "cluster": "598 (1.66x hash)",
             "cluster+rep20%": ">= 860 (>= 2.39x hash)", "adaptive": ">= 620 (>= 1.72x hash)"},
            {"N": 2, "target": "0.95", "hash": "321", "cluster": "536 (1.67x hash)",
             "cluster+rep20%": "not reached", "adaptive": "not reached"},
            {"N": 2, "target": "0.99", "hash": "not reached", "cluster": "not reached",
             "cluster+rep20%": "not reached", "adaptive": "not reached"},
        ])

    def test_bounds_no_data_and_exact_hit(self):
        rows = [(4, "hash", 0.96, 400.0), (4, "cluster", 0.85, 900.0), (4, "cluster", 0.95, 500.0),
                (4, "cluster+rep10%", 0.90, 1200.0), (4, "cluster+rep20%", 0.99, np.nan),
                (8, "hash", 0.80, 400.0), (8, "cluster", 0.95, 300.0)]
        t = ta.exact_recall_table(self.df(rows), targets=(0.90,))
        c = harm(0.90, (0.85, 900), (0.95, 500))                  # 642.9
        recs = [{k: v for k, v in r.items() if not (isinstance(v, float) and np.isnan(v))}
                for r in t.to_dict("records")]                    # N=8 has no rep columns
        self.assertEqual(recs, [
            # rep10 hits 0.90 exactly -> exact value, ratio only "<=" because hash is a lower bound
            {"N": 4, "target": "0.90", "hash": ">= 400", "cluster": f"{c:,.0f} (<= {c / 400:.2f}x hash)",
             "cluster+rep10%": "1,200 (<= 3.00x hash)", "cluster+rep20%": "no data"},
            {"N": 8, "target": "0.90", "hash": "not reached", "cluster": ">= 300"},
        ])
        self.assertEqual(f"{c:,.0f} {c / 400:.2f}", "643 1.61")
        t = ta.exact_recall_table(self.df([(2, "cluster", 0.9, 10.0), (2, "adaptive", 0.95, 5.0)]),
                                  targets=(0.9,))
        self.assertEqual(t.to_dict("records"),
                         [{"N": 2, "target": "0.90", "cluster": "10", "adaptive": ">= 5"}])

    def test_uses_smoothed_qps(self):
        rows = [(2, "hash", 0.90, 100.0), (2, "hash", 1.0, 50.0)]
        df = self.df(rows).assign(qps_m=[90.0, 40.0])
        t = ta.exact_recall_table(df, targets=(0.95,))
        self.assertEqual(t.hash.iloc[0], f"{harm(0.95, (0.9, 90), (1.0, 40)):,.0f}")
        self.assertEqual(t.hash.iloc[0], "55")              # raw QPS would give 67


class TestCiTable(unittest.TestCase):
    def test_cells_and_order(self):
        with tempfile.TemporaryDirectory() as d:
            df = ta.load(write_folder(Path(d) / "exp"))
        t = ta.ci_table(df)
        self.assertEqual(list(t.columns), ["N", "family", "setting", "recall@10 [95% CI]",
                                           "p50 ms [95% CI]", "p99 ms [95% CI]", "QPS [95% CI]",
                                           "shards asked", "stored copies", "runs", "queries"])
        self.assertEqual(list(zip(t.family, t.setting)), [
            ("hash", "ef=16"), ("hash", "ef=64"), ("cluster", "p=1"), ("cluster", "p=2"),
            ("cluster+rep20%", "p=1"), ("adaptive", "m=0.05")])
        self.assertEqual(list(t.queries), [5, 4, 8, 4, 4, 2])
        h = t.iloc[0]
        self.assertEqual(h["p50 ms [95% CI]"], "1.20 [0.00, 3.74]")      # 1.2 + 12.706*0.2 = 3.741
        self.assertEqual(h["QPS [95% CI]"], "410 [283, 537]")            # 410 -+ 127.06
        with tempfile.TemporaryDirectory() as d:
            old = ta.ci_table(ta.load(write_old_folder(Path(d) / "old")))
        c1 = old[(old.family == "cluster") & (old.setting == "p=1")].iloc[0]
        self.assertEqual((c1["QPS [95% CI]"], c1["p50 ms [95% CI]"], c1["queries"]), ("900", "1.00", 1))

    def test_rounds_column_in_round_mode(self):
        t = ta.ci_table(round_df())
        self.assertEqual(list(t.columns)[-3:], ["runs", "rounds", "queries"])
        self.assertEqual(list(t.rounds), [3, 3, 2, 3, 3, 3, 3])


# =================================================================== paired_tests()


def round_frame(rows):
    """Rows (family, setting, p, ef, recall per round, qps per round) -> a round-mode load() frame."""
    out = []
    for fam, setting, p, ef, rec, qps in rows:
        out.append(dict(N=2, size=1, family=fam, p=p, ef_search=ef, replicate=0.0, setting=setting,
                        round_ids=";".join(str(i) for i in range(len(rec))),
                        recall_by_round=ta._join(rec), qps_by_round=ta._join(qps)))
    return pd.DataFrame(out)


class TestPairedTests(unittest.TestCase):
    """paired_tests(): one row per (N, target, clustered family), ratios per round, kinds,
    one-sidedness, Holm over the PRIMARY rows only."""

    @classmethod
    def setUpClass(cls):
        cls.t = ta.paired_tests(round_df())

    def get(self, target, fam):
        r = self.t[np.isclose(self.t.target, target) & (self.t.family == fam)]
        self.assertEqual(len(r), 1)
        return r.iloc[0]

    def test_shape(self):
        self.assertEqual(list(self.t.columns), ["N", "target", "family", "ratios", "geomean", "kind",
                                                "p", "notes", "primary", "p_holm"])
        self.assertEqual(list(zip(self.t.target, self.t.family)), [
            (0.90, "cluster"), (0.90, "cluster+rep20%"), (0.95, "cluster"), (0.95, "cluster+rep20%"),
            (0.97, "cluster"), (0.97, "cluster+rep20%")])
        self.assertEqual(list(self.t.primary), [False, False, True, False, True, False])
        with tempfile.TemporaryDirectory() as d:
            self.assertTrue(ta.paired_tests(ta.load(write_folder(Path(d) / "x"))).empty)

    def test_exact_two_sided(self):
        r = self.get(0.95, "cluster")
        exp = [harm(0.95, (C1R[i], C1[i]), (0.96, C2[i])) / harm(0.95, (0.92, H16[i]), (1.0, H64[i]))
               for i in range(3)]
        np.testing.assert_allclose(r.ratios, exp, rtol=1e-9)
        self.assertEqual(", ".join(f"{x:.2f}" for x in r.ratios), "1.23, 1.23, 1.22")
        self.assertEqual(r.kind, "exact")
        self.assertAlmostEqual(r.geomean, float(np.exp(np.mean(np.log(exp)))), places=12)
        self.assertAlmostEqual(r.p, logp(exp, "two-sided"), places=10)
        self.assertAlmostEqual(r.p, 0.000381256, places=8)
        self.assertEqual(r.notes, "")

    def test_upper_is_one_sided_less(self):
        # hash's cheapest setting (0.92) is above 0.90 -> hash QPS only a lower bound -> the ratio
        # is an upper bound -> only "ratio < 1" can be concluded
        r = self.get(0.90, "cluster")
        exp = [harm(0.90, (C1R[i], C1[i]), (0.96, C2[i])) / H16[i] for i in range(3)]
        np.testing.assert_allclose(r.ratios, exp, rtol=1e-9)
        self.assertEqual(r.kind, "upper")
        self.assertAlmostEqual(r.p, logp(exp, "less"), places=10)
        self.assertGreater(r.p, 0.95)                      # ratios > 1: no evidence for "less"
        self.assertEqual(r.p_holm, r.p)                    # exploratory: uncorrected

    def test_lower_is_one_sided_greater(self):
        r = self.get(0.95, "cluster+rep20%")
        exp = [R20[i] / harm(0.95, (0.92, H16[i]), (1.0, H64[i])) for i in range(3)]
        np.testing.assert_allclose(r.ratios, exp, rtol=1e-9)
        self.assertEqual(r.kind, "lower")
        self.assertAlmostEqual(r.p, logp(exp, "greater"), places=10)
        self.assertEqual(r.p_holm, r.p)

    def test_none_and_not_reached(self):
        r = self.get(0.90, "cluster+rep20%")              # both sides lower bounds
        self.assertEqual(r.kind, "none")
        self.assertTrue(np.isnan(r.p) and np.isnan(r.p_holm))
        self.assertEqual(r.notes, "both sides are lower bounds in some round")
        np.testing.assert_allclose(r.ratios, [R20[i] / H16[i] for i in range(3)], rtol=1e-9)
        r = self.get(0.97, "cluster+rep20%")              # rep20 recall <= 0.965 in every round
        self.assertEqual(r.ratios, [])
        self.assertTrue(np.isnan(r.geomean) and np.isnan(r.p))
        self.assertEqual(r.notes, "round 0: cluster+rep20% not reached; round 1: cluster+rep20% not "
                                  "reached; round 2: cluster+rep20% not reached")

    def test_holm_on_primary_rows_only(self):
        p95, p97 = self.get(0.95, "cluster").p, self.get(0.97, "cluster").p
        self.assertAlmostEqual(p97, logp([harm(0.97, (0.96, C2[i]), (1.0, C3[i])) /
                                          harm(0.97, (0.92, H16[i]), (1.0, H64[i])) for i in range(3)],
                                         "two-sided"), places=10)
        # two primary tests: smaller p doubled, larger p times 1 (kept monotone)
        self.assertAlmostEqual(self.get(0.95, "cluster").p_holm, 2 * p95, places=12)
        self.assertAlmostEqual(self.get(0.97, "cluster").p_holm, max(2 * p95, p97), places=12)
        self.assertAlmostEqual(self.get(0.97, "cluster").p_holm, 0.06728002, places=7)
        # exploratory rows (more tests!) did not inflate the primary correction
        self.assertEqual(int(self.t.p.notna().sum()), 4)

    def test_missing_round_and_incomplete(self):
        # hash has no point in round 1 for the target -> no test, note names the round
        df = round_frame([("hash", "ef=16", 2, 16, [0.90, 0.80, 0.90], [100, 100, 100]),
                          ("hash", "ef=64", 2, 64, [1.0, 0.85, 1.0], [50, 50, 50]),
                          ("cluster", "p=1", 1, 64, [0.8, 0.8, 0.8], [300, 300, 300]),
                          ("cluster", "p=2", 2, 64, [1.0, 1.0, 1.0], [80, 90, 70])])
        t = ta.paired_tests(df, targets=(0.95,))
        r = t.iloc[0]
        self.assertEqual(r.notes, "round 1: hash not reached")
        self.assertEqual(len(r.ratios), 2)
        self.assertTrue(np.isnan(r.p) and np.isnan(r.p_holm))
        self.assertTrue(r.primary)

    # FIXED BUG (regression test; same as TestQpsAtRecall.test_flat_smoothed_segment_is_exact), seen at the level that
    # matters: in round 0 hash ef=16 is measured slightly slower than ef=32, PAV ties them at 365,
    # frontier() drops ef=16, and hash at 0.95 becomes "at least" in that round although the curve
    # is flat there (exactly 365). The whole comparison then becomes kind "upper" (one-sided,
    # "only a hash win could be shown") instead of a two-sided "exact" test.
    def test_pav_tie_does_not_turn_comparison_one_sided(self):
        df = round_frame([("hash", "ef=16", 2, 16, [0.94] * 3, [360, 400, 400]),
                          ("hash", "ef=32", 2, 32, [0.965] * 3, [370, 380, 380]),
                          ("hash", "ef=64", 2, 64, [1.0] * 3, [300, 300, 300]),
                          ("cluster", "p=1", 1, 64, [0.8] * 3, [800, 820, 780]),
                          ("cluster", "p=2", 2, 64, [1.0] * 3, [300, 310, 290])])
        r = ta.paired_tests(df, targets=(0.95,)).iloc[0]
        self.assertEqual(r.kind, "exact")                  # got "upper"

    def test_single_round_gives_no_p(self):
        df = round_frame([("hash", "ef=16", 2, 16, [0.90], [100]), ("hash", "ef=64", 2, 64, [1.0], [50]),
                          ("cluster", "p=2", 2, 64, [0.95], [80])])
        r = ta.paired_tests(df, targets=(0.95,)).iloc[0]
        self.assertEqual(r.kind, "exact")
        np.testing.assert_allclose(r.ratios, [80 / harm(0.95, (0.9, 100), (1.0, 50))])
        self.assertTrue(np.isnan(r.p))


# =================================================================== findings()


def frame(rows):
    cols = ["N", "family", "setting", "p", "ef_search", "recall", "qps", "shards", "stored_copies"]
    return pd.DataFrame([dict(zip(cols, r)) for r in rows]).assign(size=1)


class TestFindings(unittest.TestCase):
    """findings() without per-round tests: exact-target ratios plus `no_test_reason`."""

    def test_from_loaded_folder(self):
        with tempfile.TemporaryDirectory() as d:
            df = ta.load(write_folder(Path(d) / "exp"))
        H, C = ((0.85, 410), (0.975, 305)), ((0.75, 910), (0.975, 510))
        h97, c97 = harm(0.97, *H), harm(0.97, *C)
        self.assertEqual(f"{h97:.0f} {c97 / h97:.2f}", "308 1.67")
        reason = "the design does not allow one"
        self.assertEqual(ta.findings(df, no_test_reason=reason), [
            "- **2 shards, recall exactly 0.90:** hash 360 QPS; cluster 1.66x hash; "
            "cluster+rep20% >= 2.39x hash. No significance test: the design does not allow one.",
            "- **2 shards, recall exactly 0.95:** hash 321 QPS; cluster 1.67x hash; "
            "cluster+rep20% does not reach it (p up to 1). No significance test: the design does not "
            "allow one.",
            "- **2 shards, recall exactly 0.97:** hash 308 QPS; cluster 1.67x hash; "
            "cluster+rep20% does not reach it (p up to 1). No significance test: the design does not "
            "allow one.",
            "- **2 shards, p=1, rep20%:** recall 0.750 -> 0.925 (+0.175) for 1.20x storage; QPS 910 -> 860.",
        ])
        self.assertTrue(all("No significance test" not in x for x in ta.findings(df)))

    def test_hash_lower_bound_wording_and_hash_only_group(self):
        df = frame([(2, "hash", "ef=16", 2, 16, 0.95, 500.0, 2.0, 1.0),
                    (4, "hash", "ef=64", 4, 64, 0.98, 100.0, 4.0, 1.0),
                    (4, "cluster", "p=4", 4, 64, 0.99, 120.0, 4.0, 1.0),
                    (4, "cluster", "p=1", 1, 64, 0.70, 400.0, 1.0, 1.0)])
        out = ta.findings(df)
        c = harm(0.90, (0.70, 400), (0.99, 120))
        self.assertEqual(out[0], f"- **4 shards, recall exactly 0.90:** hash at least 100 QPS (its "
                                 f"cheapest setting is already above the target); cluster <= {c / 100:.2f}x "
                                 f"hash.")
        self.assertEqual(len(out), 3)                     # N=2 (hash only) gives nothing, no crash
        self.assertEqual(ta.findings(df[df.N == 2]), [])

    def test_hash_not_reached(self):
        df = frame([(4, "hash", "ef=16", 4, 16, 0.93, 300.0, 4.0, 1.0),
                    (4, "cluster", "p=2", 2, 64, 0.94, 400.0, 2.0, 1.0)])
        out = ta.findings(df)
        self.assertEqual(out[1], "- **4 shards, recall exactly 0.95:** hash does not reach it; "
                                 "cluster does not reach it (p up to 2).")

    # FIXED BUG (regression test; findings(), `if fk == "no data" or hk == "not reached": continue`): when hash
    # does not reach a target but a clustered family does, that family is silently left out of
    # the line (and the line is dropped entirely when every clustered family reaches it). A target
    # only clustered sharding reaches is a headline result. Expected: a line for 0.95 that mentions
    # cluster; actual: no line.
    def test_family_reaching_when_hash_does_not_is_reported(self):
        df = frame([(4, "hash", "ef=16", 4, 16, 0.93, 300.0, 4.0, 1.0),
                    (4, "cluster", "p=4", 4, 64, 0.99, 200.0, 4.0, 1.0)])
        lines = [x for x in ta.findings(df) if "recall exactly 0.95" in x]
        self.assertEqual(len(lines), 1)
        self.assertIn("cluster", lines[0])

    def test_replication_lines(self):
        df = frame([(8, "cluster", "p=1 ef=16", 1, 16, 0.50, 2000.0, 1.0, 1.0),
                    (8, "cluster", "p=1 ef=64", 1, 64, 0.60, 1100.0, 1.0, 1.0),
                    (8, "cluster+rep10%", "p=1 ef=32", 1, 32, 0.58, 1500.0, 1.0, 1.1),
                    (8, "cluster+rep10%", "p=1 ef=64", 1, 64, 0.64, 1000.0, 1.0, 1.1),
                    (8, "cluster+rep5%", "p=1", 1, 64, 0.61, 1101.0, 1.0, 1.05),
                    (8, "cluster+rep20%", "p=1 ef=128", 1, 128, 0.70, 700.0, 1.0, 1.2)])
        # no hash rows -> no target lines; rep5% before rep10%; rep20% has no common ef -> no line
        self.assertEqual(ta.findings(df), [
            "- **8 shards, p=1, rep5%:** recall 0.600 -> 0.610 (+0.010) for 1.05x storage; "
            "QPS 1,100 -> 1,101.",
            "- **8 shards, p=1, rep10%:** recall 0.600 -> 0.640 (+0.040) for 1.10x storage; "
            "QPS 1,100 -> 1,000."])


class TestFindingsWithTests(unittest.TestCase):
    """findings(df, tests): wording for exact / upper / lower / none / exploratory."""

    def test_round_folder(self):
        df = round_df()
        tests = ta.paired_tests(df)
        out = ta.findings(df, tests, no_test_reason="ignored when tests exist")
        h95, h97 = harm(0.95, (0.92, 1000), (1.0, 500)), harm(0.97, (0.92, 1000), (1.0, 500))
        c90 = harm(0.90, (0.80, 2000), (0.96, 860))
        c95 = harm(0.95, (0.80, 2000), (0.96, 860))
        c97 = harm(0.97, (0.96, 860), (1.0, 1400 / 3))
        self.assertEqual(f"{c90 / 1000:.2f} {h95:.0f} {c95 / h95:.2f} {1500 / h95:.2f} {h97:.0f} "
                         f"{c97 / h97:.2f}", "1.09 727 1.23 2.06 615 1.15")
        g = tests.set_index(["target", "family"])
        p90 = g.loc[(0.90, "cluster"), "p_holm"]
        p97 = g.loc[(0.97, "cluster"), "p_holm"]
        self.assertEqual(out, [
            "- **2 shards, recall exactly 0.90:** hash at least 1,000 QPS (its cheapest setting is "
            "already above the target); cluster <= 1.09x hash (rounds: 1.09, 1.12, 1.07; geometric "
            f"mean 1.09x; one-sided paired test, uncorrected p = {p90:.3f}) - not shown to differ "
            "(hash is only a lower bound, so only a hash win could be shown); cluster+rep20% ?x hash, "
            "both are lower bounds (rounds: 1.50, 1.45, 1.56; no test: both sides are lower bounds in "
            "some round).",
            "- **2 shards, recall exactly 0.95:** hash 727 QPS; cluster 1.23x hash (rounds: 1.23, "
            "1.23, 1.22; geometric mean 1.23x; paired test, Holm-corrected p < 0.001) - **clearly "
            "faster than hash**; cluster+rep20% >= 2.06x hash (rounds: 2.06, 2.00, 2.14; geometric "
            "mean 2.07x; one-sided paired test, uncorrected p < 0.001) - faster than hash (exploratory).",
            "- **2 shards, recall exactly 0.97:** hash 615 QPS; cluster 1.15x hash (rounds: 1.18, "
            f"1.07, 1.21; geometric mean 1.15x; paired test, Holm-corrected p = {p97:.3f}) - **no clear "
            "difference**; cluster+rep20% does not reach it (p up to 1).",
            "- **2 shards, p=1, rep20%:** recall 0.800 -> 0.960 (+0.160) for 1.20x storage; "
            "QPS 2,000 -> 1,500.",
        ])
        self.assertEqual(f"{p97:.3f}", "0.067")

    # ---- every verdict branch, with hand-made test rows
    DF = frame([(2, "hash", "ef=16", 2, 16, 0.90, 1000.0, 2.0, 1.0),
                (2, "hash", "ef=64", 2, 64, 1.00, 500.0, 2.0, 1.0),
                (2, "cluster", "p=1", 1, 64, 0.80, 2000.0, 1.0, 1.0),
                (2, "cluster", "p=2", 2, 64, 1.00, 600.0, 2.0, 1.0)])

    def line(self, kind, ratios, p, primary=True, notes=""):
        tests = pd.DataFrame([dict(N=2, target=0.95, family="cluster", ratios=ratios, geomean=1.0,
                                   kind=kind, p=p, notes=notes, primary=primary, p_holm=p)])
        out = [x for x in ta.findings(self.DF, tests) if "exactly 0.95" in x]
        self.assertEqual(len(out), 1)
        return out[0].split("(rounds: ", 1)[1]

    def test_exact_branches(self):
        self.assertEqual(self.line("exact", [1.2, 1.3, 1.1], 0.01),
                         "1.20, 1.30, 1.10; geometric mean 1.00x; paired test, Holm-corrected p = 0.010) "
                         "- **clearly faster than hash**.")
        self.assertEqual(self.line("exact", [0.8, 0.7, 0.9], 0.0004),
                         "0.80, 0.70, 0.90; geometric mean 1.00x; paired test, Holm-corrected p < 0.001) "
                         "- **clearly slower than hash**.")
        # significant but the rounds disagree -> not "clearly"
        self.assertTrue(self.line("exact", [1.2, 0.99, 1.1], 0.01).endswith("- **no clear difference**."))
        self.assertTrue(self.line("exact", [1.2, 1.3, 1.1], 0.05).endswith("- **no clear difference**."))
        # exploratory: no bold, uncorrected
        self.assertEqual(self.line("exact", [1.2, 1.3, 1.1], 0.01, primary=False),
                         "1.20, 1.30, 1.10; geometric mean 1.00x; paired test, uncorrected p = 0.010) - "
                         "faster than hash (exploratory).")
        self.assertTrue(self.line("exact", [0.8, 0.7], 0.2, primary=False).endswith(
            "uncorrected p = 0.200) - no clear difference."))
        self.assertTrue(self.line("exact", [0.8, 0.7], 0.01, primary=False).endswith(
            "- slower than hash (exploratory)."))

    def test_upper_and_lower_branches(self):
        self.assertTrue(self.line("upper", [0.8, 0.7, 0.9], 0.01).endswith(
            "one-sided paired test, Holm-corrected p = 0.010) - **clearly slower than hash**."))
        self.assertTrue(self.line("upper", [1.2, 1.3, 1.1], 0.01).endswith(
            "- not shown to differ (hash is only a lower bound, so only a hash win could be shown)."))
        self.assertTrue(self.line("upper", [0.8, 0.7, 0.9], 0.2).endswith(
            "- not shown to differ (hash is only a lower bound, so only a hash win could be shown)."))
        self.assertTrue(self.line("lower", [1.2, 1.3, 1.1], 0.01).endswith(
            "one-sided paired test, Holm-corrected p = 0.010) - **clearly faster than hash**."))
        self.assertTrue(self.line("lower", [0.8, 0.7, 0.9], 0.01).endswith(
            "- not shown to differ (this side is only a lower bound)."))
        self.assertTrue(self.line("lower", [1.2, 1.3], 0.01, primary=False).endswith(
            "uncorrected p = 0.010) - faster than hash (exploratory)."))

    def test_no_test_branches(self):
        self.assertEqual(self.line("none", [1.2, 1.3], np.nan,
                                   notes="both sides are lower bounds in some round"),
                         "1.20, 1.30; no test: both sides are lower bounds in some round).")
        self.assertEqual(self.line("exact", [1.2], np.nan), "1.20; no test: fewer than 2 rounds).")
        self.assertEqual(self.line("exact", [1.2, 1.1], np.nan, notes="round 2: hash not reached"),
                         "1.20, 1.10; no test: round 2: hash not reached).")


# =================================================================== report() and CLI


class TestReport(unittest.TestCase):
    """report(): section order, method/round notes, files written."""

    @staticmethod
    def heads(md):
        return [line for line in md.splitlines() if line.startswith("#")]

    def test_run_mode(self):
        with tempfile.TemporaryDirectory() as d:
            folder = write_folder(Path(d) / "exp")
            md = ta.report(folder, "My title", ["Intro line."], "test_plot.png",
                           no_test_reason="all hash runs came first")
            self.assertTrue((folder / "plots" / "test_plot.png").exists())
            written = pd.read_csv(folder / "fair_comparison.csv")
            self.assertEqual(list(written.columns), LOAD_COLUMNS)
            self.assertFalse((folder / "paired_tests.csv").exists())
        self.assertTrue(md.startswith("# My title\n\nIntro line.\n\n" + ta.METHOD_NOTE[0] + "\n\n"
                                      "## What the numbers say\n"), md[:300])
        self.assertIn("(analysis version 3)", ta.METHOD_NOTE[0])
        self.assertNotIn("**Rounds.**", md)
        self.assertEqual(self.heads(md), [
            "# My title", "## What the numbers say", "## Throughput at exactly the target recall",
            "## Descriptive: fastest measured setting that reaches each target",
            "## Every setting with 95% confidence intervals"])
        self.assertIn("No significance test: all hash runs came first.", md)
        self.assertIn("| N | target | hash | cluster | cluster+rep20% | adaptive |\n|---|---|---|---|---|---|\n"
                      "| 2 | 0.80 | >= 410 | 775 (<= 1.89x hash) | >= 860 (?x hash, both are lower "
                      "bounds) | >= 620 (?x hash, both are lower bounds) |", md)
        self.assertIn("| 2 | >= 0.80 | ef=16: 410 QPS (recall 0.850) | p=2: 510 QPS (recall 0.975), "
                      "1.24x hash |", md)
        # exact table and plot come before the descriptive table
        i_exact, i_plot = md.index("| 2 | 0.80 |"), md.index("![Recall vs throughput](plots/test_plot.png)")
        self.assertLess(i_exact, i_plot)
        self.assertLess(i_plot, md.index("| 2 | >= 0.80 |"))
        self.assertIn("| shards asked | stored copies | runs | queries |", md)

    def test_round_mode(self):
        with tempfile.TemporaryDirectory() as d:
            folder = write_round_folder(Path(d) / "r")
            md = ta.report(folder, "R", [], "r.png", round_size=2)
            pt = pd.read_csv(folder / "paired_tests.csv")
            fc = pd.read_csv(folder / "fair_comparison.csv")
            sens = pd.read_csv(folder / "sensitivity.csv")
        self.assertIn(ta.METHOD_NOTE[0] + "\n\n" + ta.ROUND_NOTE[0] + "\n\n## What the numbers say", md)
        self.assertEqual(self.heads(md), [
            "# R", "## What the numbers say", "## How sure is this? Intervals and sensitivity checks",
            "## Warning: incomplete configurations",
            "## Throughput at exactly the target recall",
            "## Descriptive: fastest measured setting that reaches each target",
            "## Every setting with 95% confidence intervals"])
        self.assertIn("- cluster p=1 ef=16 on 2 shards has 2 of 3 rounds", md)
        self.assertIn("**clearly faster than hash**", md)
        self.assertIn("| runs | rounds | queries |", md)
        self.assertEqual(len(pt), 6)
        self.assertEqual(pt.ratios[2], "1.2262;1.2343;1.2174")
        self.assertIn("round_ids", fc.columns)
        self.assertEqual(sorted(sens.method.unique()), ["hull", "reported"])     # no mean_ms: no cross-fit
        self.assertEqual(len(sens), 12)

    def test_none_without_data(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(ta.report(Path(d) / "missing", "t", [], "x.png"))

    def test_plot_with_families_outside_the_fixed_colours(self):
        with tempfile.TemporaryDirectory() as d:
            df = ta.load(write_folder(Path(d) / "exp"))
            extra = df[df.family == "cluster+rep20%"].assign(
                family="cluster+rep35%", recall=0.94, recall_lo=0.93, recall_hi=0.95, qps=700.0,
                qps_lo=650.0, qps_hi=750.0, qps_m=700.0)
            df = pd.concat([df, extra], ignore_index=True)
            path = ta.plot(df, Path(d), "x.png", "t")
            self.assertTrue((Path(d) / path).exists())

    def test_cli_help(self):
        out = subprocess.run([sys.executable, str(ROOT / "scripts" / "tradeoff_analysis.py"), "--help"],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("--round-size", out.stdout)
        self.assertIn("folder", out.stdout)


# =================================================================== Experiment 8


@functools.lru_cache(maxsize=1)
def exp8():
    return ta.load(EXP8)      # read-only: load() writes nothing


def exp8_row(df, n, fam, setting):
    r = df[(df.N == n) & (df.family == fam) & (df.setting == setting)]
    assert len(r) == 1, (n, fam, setting)
    return r.iloc[0]


@unittest.skipUnless((EXP8 / "summary.csv").exists(), "Experiment 8 results not present")
class TestExp8Golden(unittest.TestCase):
    """Golden: load() on the real Experiment 8 folder reproduces tests/golden/exp8_fair_comparison.csv."""

    def test_reproduces_reference(self):
        ref = pd.read_csv(GOLDEN)
        got = exp8()
        self.assertEqual(list(got.columns), list(ref.columns))
        self.assertEqual(len(got), len(ref))
        for col in ("family", "setting", "qps_runs"):
            self.assertEqual(list(got[col].astype(str)), list(ref[col].astype(str)), col)
        for col in [c for c in ref.columns if c not in ("family", "setting", "qps_runs")]:
            np.testing.assert_allclose(got[col].to_numpy(float), ref[col].to_numpy(float),
                                       rtol=0, atol=1e-9, equal_nan=True, err_msg=col)

    def test_reference_tables_from_golden(self):
        ref = pd.read_csv(GOLDEN)
        for fn in (ta.equal_recall, ta.exact_recall_table):
            pd.testing.assert_frame_equal(fn(exp8()).astype(str), fn(ref).astype(str))
        self.assertEqual(ta.findings(exp8()), ta.findings(ref))
        self.assertTrue(ta.paired_tests(exp8()).empty)           # no rounds in Exp 8

    def test_exact_recall_headline(self):
        t = ta.exact_recall_table(exp8())
        got = t[t.N.isin([4, 8]) & t.target.isin(["0.90", "0.95"])].to_dict("records")
        self.assertEqual(got, [
            {"N": 4, "target": "0.90", "hash": ">= 424", "cluster": "496 (<= 1.17x hash)",
             "cluster+rep10%": "553 (<= 1.31x hash)", "cluster+rep20%": "610 (<= 1.44x hash)"},
            # hash 416 = 1/QPS interpolation ef16 (0.9474, 423.51) -> ef32 (0.9794, smoothed 349.44);
            # checked by hand: 416.45
            {"N": 4, "target": "0.95", "hash": "416", "cluster": "434 (1.04x hash)",
             "cluster+rep10%": "456 (1.09x hash)", "cluster+rep20%": "470 (1.13x hash)"},
            {"N": 8, "target": "0.90", "hash": ">= 206", "cluster": "318 (<= 1.54x hash)",
             "cluster+rep10%": "357 (<= 1.74x hash)", "cluster+rep20%": "393 (<= 1.91x hash)"},
            {"N": 8, "target": "0.95", "hash": ">= 206", "cluster": "not reached",
             "cluster+rep10%": "not reached", "cluster+rep20%": "not reached"},
        ])

    def test_findings_headline(self):
        out = ta.findings(exp8(), no_test_reason="all hash runs came first")
        self.assertIn("- **4 shards, recall exactly 0.95:** hash 416 QPS; cluster 1.04x hash; "
                      "cluster+rep10% 1.09x hash; cluster+rep20% 1.13x hash. No significance test: all "
                      "hash runs came first.", out)
        self.assertEqual(len(out), 15)


@unittest.skipUnless((EXP8 / "summary.csv").exists() and (EXP8 / "runs").is_dir(),
                     "Experiment 8 results not present")
class TestExp8HandChecks(unittest.TestCase):
    """Independent recomputation of Experiment 8 numbers from the raw files with plain
    pandas/numpy/scipy (no tradeoff_analysis helpers)."""

    @classmethod
    def setUpClass(cls):
        cls.tp = pd.read_csv(EXP8 / "throughput.csv")

    def tp16(self, strategy, n, p, ef, rep=0.0):
        t = self.tp
        return t[(t.strategy == strategy) & (t.N == n) & (t.p == p) & (t.ef_search == ef) &
                 (t.replicate == rep) & (t.concurrency == 16)].qps.to_numpy()

    def test_distinct_query_recall(self):
        for n, fam, setting, prefix, exp_mean in (
                (4, "cluster", "p=1", "cluster_p1_n4_size100000_uniform", 0.669307923771),
                (8, "hash", "ef=32", "hash_p8_ef32_n8_size100000_uniform", 0.986659979940)):
            files = sorted(glob.glob(str(EXP8 / "runs" / f"{prefix}_rep*.csv")))
            self.assertEqual(len(files), 5)
            per_query = {}
            for f in files:
                d = pd.read_csv(f)
                for q, v in zip(d["query"], d["recall"]):
                    per_query.setdefault(q, []).append(v)
            values = np.array([np.mean(v) for v in per_query.values()])
            r = exp8_row(exp8(), n, fam, setting)
            self.assertEqual(r.queries, len(values))
            self.assertEqual(r.queries, 997)           # 5 x 1000 draws from one query pool
            self.assertAlmostEqual(r.recall, values.mean(), places=12)
            self.assertAlmostEqual(r.recall, exp_mean, places=11)
            se = values.std(ddof=1) / np.sqrt(len(values))
            self.assertAlmostEqual(r.recall_lo, r.recall - 1.96 * se, delta=0.003)
            self.assertAlmostEqual(r.recall_hi, r.recall + 1.96 * se, delta=0.003)

    def test_qps_t_interval_at_concurrency_16(self):
        for n, fam, setting, args, exp in (
                (4, "hash", "ef=32", ("hash", 4, 4, 32), (343.944774704, 275.523367064, 412.366182344)),
                (4, "cluster", "p=2", ("cluster", 4, 2, 64), (560.481235267, 206.438983918, 914.523486615))):
            x = self.tp16(*args)
            self.assertEqual(len(x), 3)
            m = x.mean()
            h = stats.t.ppf(0.975, len(x) - 1) * x.std(ddof=1) / np.sqrt(len(x))
            r = exp8_row(exp8(), n, fam, setting)
            self.assertEqual(r.conc, 16)
            np.testing.assert_allclose([r.qps, r.qps_lo, r.qps_hi], [m, max(0.0, m - h), m + h],
                                       rtol=0, atol=1e-9)
            np.testing.assert_allclose([r.qps, r.qps_lo, r.qps_hi], exp, rtol=0, atol=1e-6)

    def test_pav_by_hand(self):
        # hash N=4 in ef order: 423.51, 343.94, 354.93, 271.13 -> ef32 < ef64 violates, so both
        # become their mean; N=2 likewise ef32 752.59 < ef64 758.95
        for n, efs in ((4, (32, 64)), (2, (32, 64))):
            a, b = (self.tp16("hash", n, n, e).mean() for e in efs)
            self.assertLess(a, b)
            for e in efs:
                r = exp8_row(exp8(), n, "hash", f"ef={e}")
                self.assertAlmostEqual(r.qps_m, (a + b) / 2, places=9)
        self.assertAlmostEqual(exp8_row(exp8(), 4, "hash", "ef=32").qps_m, 349.436835, places=5)
        self.assertAlmostEqual(exp8_row(exp8(), 2, "hash", "ef=64").qps_m, 755.771227, places=5)
        # everything else in Exp 8 was already monotone
        others = exp8()[~((exp8().family == "hash") & exp8().ef_search.isin([32, 64]) &
                          exp8().N.isin([2, 4]))]
        np.testing.assert_allclose(others.qps_m, others.qps)

    def test_one_over_qps_interpolation_by_hand(self):
        g = pd.read_csv(GOLDEN)

        def pt(n, fam, setting):
            r = exp8_row(g, n, fam, setting)
            return r.recall, r.qps_m
        # N=4 hash frontier on smoothed QPS: ef=32 (0.9794) ties ef=64 (0.9936) at 349.44 -> dropped
        h16, h64 = pt(4, "hash", "ef=16"), pt(4, "hash", "ef=64")
        self.assertEqual(pt(4, "hash", "ef=32")[1], h64[1])
        h95 = harm(0.95, h16, h64)
        c95 = harm(0.95, pt(4, "cluster", "p=3"), pt(4, "cluster", "p=4"))
        self.assertAlmostEqual(h95, 418.59, delta=0.01)
        self.assertAlmostEqual(c95, 433.66, delta=0.01)
        self.assertEqual(f"{h95:,.0f} {c95:,.0f} {c95 / h95:.2f}", "419 434 1.04")
        # 1/QPS interpolation is below linear-in-QPS interpolation (v2 gave 437 and 420)
        (r3, q3), (r4, q4) = pt(4, "cluster", "p=3"), pt(4, "cluster", "p=4")
        self.assertLess(c95, q3 + (0.95 - r3) / (r4 - r3) * (q4 - q3))
        c90 = harm(0.90, pt(4, "cluster", "p=2"), pt(4, "cluster", "p=3"))
        self.assertEqual(f"{c90:,.0f} {c90 / pt(4, 'hash', 'ef=16')[1]:.2f}", "496 1.17")
        c90_8 = harm(0.90, pt(8, "cluster", "p=3"), pt(8, "cluster", "p=4"))
        self.assertEqual(f"{c90_8:,.0f}", "318")

    def test_welch_p_still_correct(self):
        h, c = self.tp16("hash", 4, 4, 32), self.tp16("cluster", 4, 2, 64)
        self.assertAlmostEqual(welch_by_hand(c, h), 0.114263968, places=8)
        self.assertAlmostEqual(ta.welch_p(c, h), welch_by_hand(c, h), places=12)


if __name__ == "__main__":
    unittest.main()
