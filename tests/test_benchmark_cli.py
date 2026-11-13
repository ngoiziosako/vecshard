"""Pins scripts/run_benchmark.py end to end: CSV columns, run/variant names and deterministic numbers.

Runs one small grid (hash + cluster, replication 0 and 0.2, efSearch sweep 16/64, p=1/2, N=2)
in-process with the exact "flat" backend, writing to a throw-away results/<unique> folder.
Pinned recall / fan-out / storage values come from this exact command on synthetic data
(seed 42), so any change to data generation, routing, merging or naming makes a test fail.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import unittest
import uuid
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent.parent

# Full grid requested by the task, with one concurrency level to keep the run ~20 s.
ARGS = ["--quick", "--mode", "inprocess", "--no-pg", "--backend", "flat", "--nodes", "2",
        "--strategies", "hash", "cluster", "--replicate", "0", "0.2", "--ef-sweep", "16", "64",
        "--probes", "1", "2", "--workloads", "uniform", "--no-drift", "--tp-repeats", "1",
        "--concurrency", "1"]

RUNS = [  # (run, variant, p, ef_search, replicate, recall_at_k, nodes_mean, stored_copies)
    ("hash_p2_ef16_n2_size20000_uniform_rep0", "hash (all N) ef=16", 2, 16, 0.0, 1.0, 2.0, 1.0),
    ("hash_p2_ef64_n2_size20000_uniform_rep0", "hash (all N) ef=64", 2, 64, 0.0, 1.0, 2.0, 1.0),
    ("cluster_p1_ef16_n2_size20000_uniform_rep0", "cluster p=1 ef=16", 1, 16, 0.0, 0.926, 1.0, 1.0),
    ("cluster_p1_ef64_n2_size20000_uniform_rep0", "cluster p=1 ef=64", 1, 64, 0.0, 0.926, 1.0, 1.0),
    ("cluster_p2_ef16_n2_size20000_uniform_rep0", "cluster p=2 ef=16", 2, 16, 0.0, 1.0, 2.0, 1.0),
    ("cluster_p2_ef64_n2_size20000_uniform_rep0", "cluster p=2 ef=64", 2, 64, 0.0, 1.0, 2.0, 1.0),
    ("clusterrep20_p1_ef16_n2_size20000_uniform_rep0", "cluster+rep20% p=1 ef=16", 1, 16, 0.2, 0.985, 1.0, 1.2),
    ("clusterrep20_p1_ef64_n2_size20000_uniform_rep0", "cluster+rep20% p=1 ef=64", 1, 64, 0.2, 0.985, 1.0, 1.2),
    ("clusterrep20_p2_ef16_n2_size20000_uniform_rep0", "cluster+rep20% p=2 ef=16", 2, 16, 0.2, 1.0, 2.0, 1.2),
    ("clusterrep20_p2_ef64_n2_size20000_uniform_rep0", "cluster+rep20% p=2 ef=64", 2, 64, 0.2, 1.0, 2.0, 1.2),
]

SUMMARY_COLUMNS = [
    "run", "strategy", "p", "N", "size", "workload", "rep", "ef_search", "replicate", "stored_copies",
    "mode", "backend", "storage", "variant", "margin", "delay_ms", "jitter_ms", "p50_ms", "p95_ms",
    "p99_ms", "mean_ms", "recall_at_k", "nodes_mean", "messages_mean", "bytes_per_query",
    "fanout_p99_ms", "route_mean_ms", "merge_mean_ms", "query_load_cv", "second_round_share",
    "busiest_shard_share"]
BUILD_COLUMNS = [
    "strategy", "N", "size", "backend", "replicate", "stored_copies", "storage", "router_build_ms",
    "delay_ms", "jitter_ms", "load_wall_s", "index_ms_per_vec", "store_ms_per_vec",
    "pg_index_build_wall_s", "pg_index_build_max_shard_s", "size_cv", "shard_sizes"]
THROUGHPUT_COLUMNS = [
    "strategy", "p", "N", "size", "workload", "concurrency", "qps", "ef_search", "replicate",
    "backend", "tp_rep", "variant", "delay_ms", "jitter_ms", "margin"]
RUN_COLUMNS = [
    "query", "recall", "total_ms", "route_ms", "fanout_ms", "merge_ms", "slowest_shard_ms",
    "max_index_ms", "nodes", "messages", "bytes_sent", "bytes_recv", "rounds", "shards", "sum_index_ms"]


class TestRunBenchmarkCli(unittest.TestCase):
    """run_benchmark.py writes summary/build/throughput/runs CSVs with the current names and numbers."""

    @classmethod
    def setUpClass(cls):
        cls.name = f"_unittest_{uuid.uuid4().hex[:10]}"
        cls.out = ROOT / "results" / cls.name
        try:
            cls.proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "run_benchmark.py"), *ARGS, "--out", cls.name],
                cwd=ROOT, capture_output=True, text=True, timeout=600)
            if cls.proc.returncode != 0:
                raise AssertionError(f"run_benchmark.py failed:\n{cls.proc.stdout}\n{cls.proc.stderr}")
            cls.summary = pd.read_csv(cls.out / "summary.csv")
            cls.build = pd.read_csv(cls.out / "build.csv")
            cls.tp = pd.read_csv(cls.out / "throughput.csv")
        except BaseException:
            shutil.rmtree(cls.out, ignore_errors=True)
            raise

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.out, ignore_errors=True)

    # ---------- files and columns ----------
    def test_output_files(self):
        self.assertEqual(sorted(p.name for p in self.out.iterdir()),
                         ["build.csv", "config_used.yaml", "runs", "summary.csv", "throughput.csv"])
        self.assertEqual(sorted(p.name for p in (self.out / "runs").iterdir()),
                         sorted(f"{r[0]}.csv" for r in RUNS))
        self.assertIn("done. Plot with: python scripts/plot_results.py", self.proc.stdout)

    def test_csv_columns(self):
        self.assertEqual(list(self.summary.columns), SUMMARY_COLUMNS)
        self.assertEqual(list(self.build.columns), BUILD_COLUMNS)
        self.assertEqual(list(self.tp.columns), THROUGHPUT_COLUMNS)

    def test_config_used(self):
        cfg = yaml.safe_load((self.out / "config_used.yaml").read_text())
        self.assertEqual(cfg["replicate"], [0.0, 0.2])
        self.assertEqual(cfg["ef_sweep"], [16, 64])
        self.assertEqual(cfg["probes"], [1, 2])
        self.assertEqual(cfg["nodes"], [2])
        self.assertEqual(cfg["sizes"], [20000])
        self.assertEqual(cfg["queries_per_run"], 300)
        self.assertEqual(cfg["throughput_queries"], 400)
        self.assertEqual(cfg["concurrency"], [1])
        self.assertEqual(cfg["network"]["mode"], "inprocess")
        self.assertEqual(cfg["index"]["backend"], "flat")
        self.assertEqual(cfg["postgres"]["dsn"], "")
        self.assertFalse(cfg["drift"]["enabled"])
        self.assertEqual(cfg["recluster"], [])

    # ---------- summary.csv ----------
    def test_run_names_and_variants(self):
        self.assertEqual(list(self.summary.run), [r[0] for r in RUNS])
        self.assertEqual(list(self.summary.variant), [r[1] for r in RUNS])
        self.assertEqual(list(self.summary.strategy), ["hash"] * 2 + ["cluster"] * 8)

    def test_pinned_numbers(self):
        s = self.summary
        self.assertEqual(list(s.p), [r[2] for r in RUNS])
        self.assertEqual(list(s.ef_search), [r[3] for r in RUNS])
        np.testing.assert_allclose(s.replicate, [r[4] for r in RUNS], rtol=0, atol=1e-12)
        np.testing.assert_allclose(s.recall_at_k, [r[5] for r in RUNS], rtol=0, atol=1e-9)
        np.testing.assert_allclose(s.nodes_mean, [r[6] for r in RUNS], rtol=0, atol=1e-12)
        np.testing.assert_allclose(s.stored_copies, [r[7] for r in RUNS], rtol=0, atol=1e-12)
        np.testing.assert_allclose(s.messages_mean, 2 * s.nodes_mean, rtol=0, atol=1e-12)
        # 1668 bytes per shard asked: 384*4+8 sent, 10*8+10*4+4 received
        np.testing.assert_allclose(s.bytes_per_query, 1668.0 * s.nodes_mean, rtol=0, atol=1e-9)
        p1 = (s.strategy == "cluster") & (s.p == 1)
        np.testing.assert_allclose(s.busiest_shard_share[p1], 163 / 300, rtol=0, atol=1e-12)
        np.testing.assert_allclose(s.query_load_cv[p1], 0.0866666666666666, rtol=0, atol=1e-12)
        np.testing.assert_allclose(s.busiest_shard_share[~p1], 0.5, rtol=0, atol=1e-12)
        np.testing.assert_allclose(s.query_load_cv[~p1], 0.0, rtol=0, atol=1e-12)
        self.assertTrue((s.second_round_share == 0).all())

    def test_constant_tags(self):
        s = self.summary
        self.assertTrue((s.N == 2).all() and (s["size"] == 20000).all())
        self.assertTrue((s.workload == "uniform").all() and (s.rep == 0).all())
        self.assertTrue((s["mode"] == "inprocess").all() and (s.backend == "flat").all())
        self.assertTrue((s.storage == "memory").all())
        self.assertTrue(s.margin.isna().all())
        self.assertTrue((s.delay_ms == 0).all() and (s.jitter_ms == 0).all())
        for c in ("p50_ms", "p95_ms", "p99_ms", "mean_ms", "fanout_p99_ms"):
            self.assertTrue((s[c] > 0).all(), c)
        self.assertTrue((s.p50_ms <= s.p95_ms).all() and (s.p95_ms <= s.p99_ms).all())

    # ---------- build.csv ----------
    def test_build(self):
        b = self.build
        self.assertEqual(list(b.strategy), ["hash", "cluster", "cluster"])
        np.testing.assert_allclose(b.replicate, [0.0, 0.0, 0.2], rtol=0, atol=1e-12)
        np.testing.assert_allclose(b.stored_copies, [1.0, 1.0, 1.2], rtol=0, atol=1e-12)
        self.assertEqual(list(b.shard_sizes), ["10018-9982", "9848-10152", "11806-12194"])
        np.testing.assert_allclose(b.size_cv, [0.0018, 0.0152, 0.0161666666666666], rtol=0, atol=1e-12)
        self.assertTrue((b.backend == "flat").all() and (b.storage == "memory").all())
        self.assertTrue((b.N == 2).all() and (b["size"] == 20000).all())
        self.assertTrue((b.store_ms_per_vec == 0).all())
        self.assertTrue((b.pg_index_build_max_shard_s == 0).all())

    # ---------- throughput.csv ----------
    def test_throughput(self):
        t = self.tp
        self.assertEqual(len(t), 10)
        self.assertEqual(list(t.variant), [r[1] for r in RUNS])
        self.assertEqual(list(t.ef_search), [r[3] for r in RUNS])
        np.testing.assert_allclose(t.replicate, [r[4] for r in RUNS], rtol=0, atol=1e-12)
        self.assertEqual(list(t.p), [r[2] for r in RUNS])
        self.assertTrue((t.concurrency == 1).all() and (t.tp_rep == 0).all())
        self.assertTrue((t.qps > 0).all())
        self.assertTrue(t.margin.isna().all())

    # ---------- runs/*.csv ----------
    def test_per_query_files(self):
        for run, _, p, _, _, recall, nodes, _ in RUNS:
            r = pd.read_csv(self.out / "runs" / f"{run}.csv")
            self.assertEqual(list(r.columns), RUN_COLUMNS, run)
            self.assertEqual(len(r), 300, run)
            self.assertAlmostEqual(r.recall.mean(), recall, places=9, msg=run)
            self.assertTrue((r.nodes == nodes).all(), run)
            self.assertTrue((r.messages == 2 * r.nodes).all(), run)
            self.assertTrue((r.rounds == 1).all(), run)
            self.assertTrue((r.bytes_sent == 1544 * r.nodes).all(), run)
            self.assertTrue((r.bytes_recv == 124 * r.nodes).all(), run)
            if run.startswith("hash"):
                self.assertEqual(set(r.shards.astype(str)), {"0-1"}, run)   # always 0..N-1
        a = pd.read_csv(self.out / "runs" / "cluster_p1_ef16_n2_size20000_uniform_rep0.csv")
        b = pd.read_csv(self.out / "runs" / "clusterrep20_p1_ef16_n2_size20000_uniform_rep0.csv")
        c = pd.read_csv(self.out / "runs" / "cluster_p2_ef16_n2_size20000_uniform_rep0.csv")
        # p=2 lists shards nearest first, so it starts with the p=1 shard
        self.assertEqual([s.split("-")[0] for s in c.shards.astype(str)], list(a.shards.astype(str)))
        self.assertEqual(c.shards.astype(str).value_counts().to_dict(), {"0-1": 163, "1-0": 137})
        # replication changes what is stored, not which shard a query asks
        self.assertEqual(list(a.shards), list(b.shards))
        self.assertEqual(a.shards.astype(str).value_counts().to_dict(), {"0": 163, "1": 137})
        self.assertTrue((b.recall >= a.recall).all())


if __name__ == "__main__":
    unittest.main()
