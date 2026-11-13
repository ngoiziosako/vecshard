"""Tests for parts of the measurement harness that had none (review of 23 Oct, section 5.2):

  - throughput_run really sends every query, from several client threads
  - drift_run / recluster_run: the CSV columns and the facts they must show
    (hash stays balanced, new topics unbalance clusters, re-clustering moves
    vectors and restores balance)
  - report_experiments.py: its helpers, a run on an empty results folder, and
    every experiment report builder on the real results (read-only)
  - Experiment 9: today's analysis reproduces the saved tables (tests/golden/)

Nothing here writes into results/: drift files go to a temp folder and the
report builders run with saving switched off.
"""
from __future__ import annotations

import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import report_experiments as rep  # noqa: E402
import run_benchmark as rb  # noqa: E402
import tradeoff_analysis as ta  # noqa: E402
from vecshard import data as D  # noqa: E402
from vecshard.cluster import LocalCluster  # noqa: E402
from vecshard.coordinator import Coordinator  # noqa: E402
from vecshard.metrics import exact_topk  # noqa: E402
from vecshard.routers import make_router  # noqa: E402

GOLDEN = Path(__file__).parent / "golden"
EXP9 = ROOT / "results" / "exp9_fair_rerun"
DIM = 32


class TestThroughputRun(unittest.TestCase):
    def test_every_query_is_sent_from_several_threads(self):
        seen, threads, lock = [], set(), threading.Lock()

        class Co:
            def search(self, q):
                with lock:
                    seen.append(int(q[0]))
                    threads.add(threading.get_ident())

        class Ds:
            queries = np.arange(300, dtype=np.float32).reshape(300, 1)

        order = np.arange(300)
        qps = rb.throughput_run(Co(), Ds, order, threads=4)
        self.assertGreater(qps, 0)
        self.assertEqual(len(seen), 300 + 50)                # 50 unrecorded warm-up queries first
        self.assertEqual(sorted(seen[50:]), list(range(300)))
        self.assertGreater(len(threads), 1)


def small_cfg(tmp: Path) -> dict:
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    cfg.update(dataset="synthetic", dim=DIM, queries_per_run=100, seed=42, recluster=["incremental", "full"])
    cfg["index"]["backend"] = "flat"
    cfg["postgres"]["dsn"] = ""
    cfg["network"].update(mode="inprocess", jitter_ms=0.0)
    cfg["drift"].update(batches=2, streaming_inserts=30, share=0.2, enabled=True)
    cfg["cluster_router"]["over_factor"] = 4
    return cfg


class TestDriftAndRecluster(unittest.TestCase):
    """measure_drift on 6,000 synthetic vectors + 1,200 new-topic vectors, exact index, 4 shards."""

    DRIFT_COLUMNS = ["strategy", "p", "N", "size", "backend", "storage", "delay_ms", "jitter_ms", "batch",
                     "inserted_drift", "size_cv", "max_shard_share", "drift_query_recall",
                     "bulk_index_ms_per_vec", "bulk_store_ms_per_vec", "bulk_route_ms",
                     "insert_p50_ms", "insert_p95_ms", "insert_p99_ms", "insert_mean_ms"]
    RECLUSTER_COLUMNS = ["strategy", "N", "size", "stored_vectors", "method", "p", "size_cv",
                         "max_shard_share", "recall_normal", "recall_new_topic", "p50_ms", "p99_ms",
                         "nodes_mean", "kmeans_s", "vectors_moved", "moved_share", "moved_mb", "rebuild_s"]

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        out = Path(cls.tmp.name)
        cfg = small_cfg(out)
        ds = D.synthetic(6000, dim=DIM, n_queries=100, drift_size=1200, seed=42)
        ids = np.arange(len(ds.corpus), dtype=np.int64)
        ex = rb.RunContext(cfg, ds, exact_topk(ds.corpus, ds.queries, 10), ids, 6000, out, 0.0, 0.0, "")
        cls.sizes_before = {}
        with mock.patch.object(rb, "log", lambda msg: None):
            for strategy in ("hash", "cluster"):
                router = make_router(strategy, 4, ds.corpus, over_factor=4, seed=42)
                with LocalCluster(4, DIM, mode="inprocess", backend="flat") as clients:
                    co = Coordinator(router, clients, k=10)
                    co.insert(ds.corpus, ids, durable=False)
                    cls.sizes_before[strategy] = co.shard_sizes()
                    rb.measure_drift(co, ex, rb.Layout(strategy, 4, 0.0, "memory", co.shard_sizes()))
        cls.drift = pd.read_csv(out / "drift.csv")
        cls.rc = pd.read_csv(out / "recluster.csv")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def d(self, strategy):
        return self.drift[self.drift.strategy == strategy].reset_index(drop=True)

    def r(self, method, p=None, strategy="cluster"):
        t = self.rc[(self.rc.strategy == strategy) & (self.rc.method == method)]
        return t if p is None else t[t.p == p].iloc[0]

    # ---------- drift.csv ----------
    def test_drift_columns_and_rows(self):
        self.assertEqual(list(self.drift.columns), self.DRIFT_COLUMNS)
        self.assertEqual(list(self.drift.strategy), ["hash"] * 2 + ["cluster"] * 2)
        self.assertEqual(list(self.drift.batch), [1, 2, 1, 2])
        self.assertEqual(list(self.drift.p), [4, 4, 2, 2])          # hash asks all 4, cluster 2

    def test_inserted_counts(self):
        # 1,200 drift vectors: 120 held out as queries, 30 streamed one by one, 1,050 in 2 batches
        for s in ("hash", "cluster"):
            self.assertEqual(list(self.d(s).inserted_drift), [30 + 525, 30 + 1050])

    def test_hash_stays_balanced_and_exact(self):
        h = self.d("hash")
        self.assertTrue((h.size_cv < 0.05).all())
        self.assertTrue((h.drift_query_recall == 1.0).all())        # exact index, every shard asked

    def test_new_topics_unbalance_clusters(self):
        c, h = self.d("cluster"), self.d("hash")
        self.assertGreater(c.size_cv.iloc[-1], h.size_cv.iloc[-1])
        self.assertGreaterEqual(c.size_cv.iloc[-1], c.size_cv.iloc[0] - 1e-9)   # grows with more drift
        self.assertTrue(((c.drift_query_recall > 0.5) & (c.drift_query_recall <= 1.0)).all())

    def test_insert_latency_is_reported(self):
        self.assertTrue((self.drift.insert_p50_ms > 0).all())
        self.assertTrue((self.drift.insert_p99_ms >= self.drift.insert_p50_ms).all())

    # ---------- recluster.csv ----------
    def test_recluster_columns_and_rows(self):
        self.assertEqual(list(self.rc.columns), self.RECLUSTER_COLUMNS)
        got = list(zip(self.rc.strategy, self.rc.method, self.rc.p))
        self.assertEqual(got, [("hash", "none", 4),
                               ("cluster", "none", 1), ("cluster", "none", 2),
                               ("cluster", "incremental", 1), ("cluster", "incremental", 2),
                               ("cluster", "full", 1), ("cluster", "full", 2)])
        self.assertTrue((self.rc.stored_vectors == 6000 + 1080).all())

    def test_doing_nothing_costs_nothing(self):
        none = self.rc[self.rc.method == "none"]
        for col in ("kmeans_s", "vectors_moved", "moved_share", "moved_mb", "rebuild_s"):
            self.assertTrue((none[col] == 0).all(), col)

    def test_hash_row(self):
        h = self.r("none", 4, "hash")
        self.assertEqual((h.recall_normal, h.recall_new_topic, h.nodes_mean), (1.0, 1.0, 4.0))

    def test_reclustering_moves_vectors_and_full_moves_more(self):
        inc, full = self.r("incremental", 1), self.r("full", 1)
        self.assertGreater(inc.vectors_moved, 0)
        self.assertGreater(full.vectors_moved, inc.vectors_moved)   # incremental keeps old clusters put
        for row in (inc, full):
            self.assertAlmostEqual(row.moved_share, row.vectors_moved / 7080)
            self.assertAlmostEqual(row.moved_mb, row.vectors_moved * DIM * 4 / 1e6)
            self.assertGreater(row.kmeans_s, 0)
            self.assertGreater(row.rebuild_s, 0)

    def test_full_recluster_restores_balance(self):
        self.assertLess(self.r("full", 1).size_cv, self.r("none", 1).size_cv)

    def test_new_topic_recall_does_not_get_worse(self):
        none = self.r("none", 1).recall_new_topic
        self.assertGreaterEqual(self.r("incremental", 1).recall_new_topic, none - 0.02)
        self.assertGreaterEqual(self.r("full", 1).recall_new_topic, none - 0.02)

    def test_asking_two_shards_never_lowers_recall(self):
        for m in ("none", "incremental", "full"):
            self.assertGreaterEqual(self.r(m, 2).recall_normal, self.r(m, 1).recall_normal)
            self.assertEqual((self.r(m, 1).nodes_mean, self.r(m, 2).nodes_mean), (1.0, 2.0))


class TestReportHelpers(unittest.TestCase):
    S = pd.DataFrame({"strategy": ["hash", "hash", "cluster", "cluster", "cluster"],
                      "p": [4, 4, 1, 1, 1], "recall_at_k": [1.0, 0.98, 0.6, 0.7, 0.8],
                      "p50_ms": [5.0, 7.0, 1.0, 2.0, 9.0], "p99_ms": [9.0, 11.0, 3.0, 4.0, 5.0],
                      "nodes_mean": [4.0, 4.0, 1.0, 1.0, 1.0], "bytes_per_query": [8.0, 8.0, 2.0, 2.0, 2.0]})

    def test_summarise_takes_the_median_over_repeats(self):
        t = rep.summarise(self.S, ["strategy", "p"]).set_index("strategy")
        self.assertEqual(list(t.columns), ["p", "recall", "p50", "p99", "shards", "kb"])
        self.assertAlmostEqual(t.loc["hash", "recall"], 0.99)
        self.assertAlmostEqual(t.loc["hash", "p50"], 6.0)
        self.assertAlmostEqual(t.loc["cluster", "recall"], 0.7)
        self.assertAlmostEqual(t.loc["cluster", "p50"], 2.0)

    def test_qps_at_uses_the_most_clients_by_default(self):
        tp = pd.DataFrame({"strategy": ["hash"] * 4, "concurrency": [1, 16, 16, 16],
                           "qps": [50.0, 100.0, 300.0, 200.0]})
        t = rep.qps_at(tp, ["strategy"])
        self.assertEqual(list(t.columns), ["strategy", "qps@16"])
        self.assertEqual(t["qps@16"].iloc[0], 200.0)
        self.assertEqual(rep.qps_at(tp, ["strategy"], conc=1)["qps@1"].iloc[0], 50.0)

    def test_add_variant_fills_columns_of_old_folders(self):
        t = rep.add_variant(self.S[["strategy", "p"]])
        self.assertEqual(list(t.variant), ["hash (all N)"] * 2 + ["cluster p=1"] * 3)
        self.assertTrue((t.delay_ms == 0).all() and (t.jitter_ms == 0).all())
        self.assertNotIn("variant", self.S.columns)              # the input is not changed
        kept = rep.add_variant(pd.DataFrame({"strategy": ["hash"], "p": [2], "variant": ["mine"],
                                             "delay_ms": [1.0], "jitter_ms": [2.0]}))
        self.assertEqual((kept.variant[0], kept.delay_ms[0], kept.jitter_ms[0]), ("mine", 1.0, 2.0))

    def test_runs_note_counts_measurements_from_the_data(self):
        s = pd.DataFrame({"rep": [0, 1, 2, 0, 1, 2]})
        self.assertEqual(rep.runs_note(s, pd.DataFrame({"tp_rep": [0, 0, 0]})),
                         "Latency and recall: median of 3 runs. Throughput: one measurement per setting.")
        self.assertEqual(rep.runs_note(s, pd.DataFrame({"tp_rep": [0, 1, 2]})),
                         "Latency and recall: median of 3 runs. Throughput: median of 3 measurements.")
        # folders from before tp_rep existed, or without throughput at all: one measurement
        self.assertEqual(rep.runs_note(pd.DataFrame({"rep": [0]}), pd.DataFrame({"qps": [1.0]})),
                         "Latency and recall: one run. Throughput: one measurement per setting.")
        self.assertIn("one measurement per setting", rep.runs_note(s, None))

    def test_net_name_for_an_unlisted_network(self):
        self.assertEqual(rep.net_name(3, 0.5), "+3 ms, random avg 0.5 ms")

    def test_read_missing_file_is_none(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(rep.read(Path(d), "summary.csv"))
            pd.DataFrame({"a": [1]}).to_csv(Path(d) / "summary.csv", index=False)
            self.assertEqual(rep.read(Path(d), "summary.csv").a.tolist(), [1])


class TestReportOnEmptyFolder(unittest.TestCase):
    def test_no_experiment_results_gives_the_heading_and_no_failure(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(rep, "RES", Path(d)), \
                mock.patch("builtins.print"):
            rep.main()
            files = sorted(p.relative_to(d).as_posix() for p in Path(d).rglob("*.md"))
            text = (Path(d) / "EXPERIMENTS.md").read_text(encoding="utf-8")
        # Experiment 6 always leaves a "Not run yet" note (it needs Docker); nothing else is reported.
        self.assertEqual(files, ["EXPERIMENTS.md", "exp6_docker/RESULTS.md"])
        self.assertTrue(text.startswith("# Follow-up experiments"))
        self.assertIn("Not run yet", text)
        self.assertNotIn("Report failed", text)

    def test_one_broken_experiment_does_not_stop_the_others(self):
        def boom():
            raise ValueError("bad csv")

        with tempfile.TemporaryDirectory() as d, mock.patch.object(rep, "RES", Path(d)), \
                mock.patch.object(rep, "exp2", boom), mock.patch.object(rep, "exp3", lambda: "# three\n"), \
                mock.patch("builtins.print"):
            rep.main()
            text = (Path(d) / "EXPERIMENTS.md").read_text(encoding="utf-8")
            self.assertEqual((Path(d) / "exp3_eight_shards" / "RESULTS.md").read_text(encoding="utf-8"),
                             "# three\n")
        self.assertIn("Report failed: bad csv", text)
        self.assertIn("# three", text)


class TestReportBuildersOnRealResults(unittest.TestCase):
    """Every report builder for Experiments 1-6 runs on the real results without an
    error. Saving figures is switched off, so the results folder is not touched.
    (Experiments 8 and 9 go through tradeoff_analysis.report, tested in test_analysis.)"""

    CASES = [("exp1", "exp1_rerun_faiss_500k_n2"), ("exp2", "exp2_network_delay"),
             ("exp3", "exp3_eight_shards"), ("exp4", "exp4_adaptive_probing"),
             ("exp5", "exp5_recluster"), ("exp6", "exp6_docker")]

    def test_reports_build(self):
        import matplotlib.pyplot as plt

        def no_save(fig, folder, name):
            plt.close(fig)
            return f"plots/{name}"

        ran = 0
        with mock.patch.object(rep, "save", no_save):
            for fn, folder in self.CASES:
                if not (rep.RES / folder / "summary.csv").exists():
                    continue
                with self.subTest(experiment=fn):
                    md = getattr(rep, fn)()
                    self.assertIsInstance(md, str)
                    self.assertTrue(md.startswith("# "), md[:40])
                    self.assertIn("|", md)                       # at least one table
                    self.assertNotIn("nan%", md)
                    ran += 1
        if not ran:
            self.skipTest("no experiment results present")


@unittest.skipUnless((EXP9 / "summary.csv").exists() and (EXP9 / "runs").is_dir(),
                     "Experiment 9 results not present")
class TestExp9Golden(unittest.TestCase):
    """Golden: today's analysis of the real Experiment 9 folder (3 rounds of 2 repeats)
    reproduces the tables saved when it was reported on 23 Oct."""

    @classmethod
    def setUpClass(cls):
        cls.df = ta.load(EXP9, round_size=2)          # read-only: load() writes nothing
        cls.tests = ta.paired_tests(cls.df)

    def assert_same(self, got: pd.DataFrame, ref: pd.DataFrame, text_cols: tuple) -> None:
        self.assertEqual(list(got.columns), list(ref.columns))
        self.assertEqual(len(got), len(ref))
        for col in ref.columns:
            if col in text_cols:
                self.assertEqual(list(got[col].fillna("").astype(str)),
                                 list(ref[col].fillna("").astype(str)), col)
            else:
                np.testing.assert_allclose(got[col].to_numpy(float), ref[col].to_numpy(float),
                                           rtol=0, atol=1e-9, equal_nan=True, err_msg=col)

    def test_fair_comparison_table(self):
        ref = pd.read_csv(GOLDEN / "exp9_fair_comparison.csv")
        self.assert_same(self.df, ref, ("family", "setting", "qps_runs", "qps_by_round", "round_ids",
                                        "recall_by_round"))

    def test_paired_tests_table(self):
        ref = pd.read_csv(GOLDEN / "exp9_paired_tests.csv")
        got = self.tests.assign(ratios=self.tests.ratios.map(lambda r: ";".join(f"{x:.4f}" for x in r)))
        self.assert_same(got, ref, ("family", "ratios", "kind", "notes", "primary"))

    def test_primary_comparisons(self):
        """The six comparisons fixed in advance: plain cluster vs hash at recall 0.95 and 0.97."""
        p = self.tests[self.tests.primary]
        self.assertEqual(list(zip(p.N, p.target, p.family)),
                         [(n, t, "cluster") for n in (2, 4, 8) for t in (0.95, 0.97)])
        np.testing.assert_allclose(p.geomean, [0.9124, 0.8790, 0.9759, 0.9633, 1.1153, 1.0354], atol=5e-5)
        self.assertEqual(list(p.kind), ["exact"] * 4 + ["upper", "exact"])
        self.assertTrue((p.p_holm == 1.0).all())                 # no clear difference anywhere


if __name__ == "__main__":
    unittest.main()
