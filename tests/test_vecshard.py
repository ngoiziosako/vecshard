"""Correctness checks. Run:  python -m unittest discover -s tests -v

Uses the exact "flat" backend so every expected result is deterministic.
The gRPC test starts real shard processes and is skipped if grpcio is missing.
"""
from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vecshard.cluster import LocalCluster  # noqa: E402
from vecshard.coordinator import Coordinator  # noqa: E402
from vecshard.data import synthetic, workload  # noqa: E402
from vecshard.metrics import coeff_of_variation, exact_topk, recall_at_k  # noqa: E402
from vecshard.routers import ClusterRouter, HashRouter, make_router  # noqa: E402

# Shard logs of test clusters go to the temp folder, not over the real results/logs/.
TEST_LOGS = Path(tempfile.gettempdir()) / "vecshard_test_logs"

DIM = 32


class Fixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ds = synthetic(6000, dim=DIM, n_topics=20, n_queries=100, seed=1)
        cls.ids = np.arange(len(cls.ds.corpus), dtype=np.int64)
        cls.gt = exact_topk(cls.ds.corpus, cls.ds.queries, 10)

    def run_queries(self, router, n, probe, mode="inprocess"):
        with LocalCluster(n, DIM, mode=mode, backend="flat", base_port=50151,
                          log_dir=TEST_LOGS) as clients:
            co = Coordinator(router, clients, k=10, probe=probe)
            co.insert(self.ds.corpus, self.ids)
            sizes = co.shard_sizes()
            rec, nodes = [], []
            for qi, q in enumerate(self.ds.queries):
                found, _, st, _ = co.search(q)
                rec.append(recall_at_k(found, self.gt[qi]))
                nodes.append(st.nodes_contacted)
            return float(np.mean(rec)), float(np.mean(nodes)), sizes


class TestRouters(Fixture):
    def test_hash_is_balanced_and_asks_everyone(self):
        r = HashRouter(4)
        owner = r.assign(self.ds.corpus, self.ids)
        self.assertLess(coeff_of_variation(np.bincount(owner, minlength=4)), 0.05)
        self.assertEqual(r.route(self.ds.queries[0]), [0, 1, 2, 3])

    def test_cluster_packing_is_balanced(self):
        r = ClusterRouter(4, over_factor=8).fit(self.ds.corpus)
        owner = r.assign(self.ds.corpus, self.ids)
        self.assertLess(coeff_of_variation(np.bincount(owner, minlength=4)), 0.15)

    def test_cluster_route_returns_p_distinct_shards(self):
        r = ClusterRouter(4).fit(self.ds.corpus)
        for p in (1, 2, 3, 4):
            shards = r.route(self.ds.queries[0], p)
            self.assertEqual(len(shards), p)
            self.assertEqual(len(set(shards)), p)

    def test_save_and_load(self):
        import tempfile
        r = ClusterRouter(3).fit(self.ds.corpus)
        with tempfile.TemporaryDirectory() as d:
            r.save(f"{d}/router.npz")
            r2 = ClusterRouter.load(f"{d}/router.npz")
        q = self.ds.queries[5]
        self.assertEqual(r.route(q, 2), r2.route(q, 2))


class TestEndToEnd(Fixture):
    def test_hash_finds_exact_neighbours(self):
        rec, nodes, _ = self.run_queries(HashRouter(4), 4, probe=4)
        self.assertAlmostEqual(rec, 1.0)
        self.assertEqual(nodes, 4)

    def test_cluster_with_all_shards_equals_exact(self):
        r = make_router("cluster", 4, self.ds.corpus)
        rec, nodes, _ = self.run_queries(r, 4, probe=4)
        self.assertAlmostEqual(rec, 1.0)

    def test_cluster_p1_asks_one_shard_and_recall_rises_with_p(self):
        r = make_router("cluster", 4, self.ds.corpus)
        rec1, nodes1, _ = self.run_queries(r, 4, probe=1)
        rec2, _, _ = self.run_queries(r, 4, probe=2)
        self.assertEqual(nodes1, 1)
        self.assertGreater(rec1, 0.5)
        self.assertGreaterEqual(rec2, rec1)

    def test_every_vector_stored_once(self):
        _, _, sizes = self.run_queries(HashRouter(3), 3, probe=3)
        self.assertEqual(sum(sizes), len(self.ds.corpus))

    def test_skewed_workload_is_skewed(self):
        idx = workload(self.ds, "skewed", 2000)
        topics = self.ds.query_topics[idx]
        top_share = np.sort(np.bincount(topics))[::-1][: max(1, len(np.unique(self.ds.query_topics)) // 5)].sum() / len(idx)
        self.assertGreater(top_share, 0.6)


class TestAdaptiveAndRecluster(Fixture):
    def run_adaptive(self, router, n, margin):
        with LocalCluster(n, DIM, mode="inprocess", backend="flat") as clients:
            co = Coordinator(router, clients, k=10, adaptive_margin=margin)
            co.insert(self.ds.corpus, self.ids)
            rec, nodes, rounds = [], [], []
            for qi, q in enumerate(self.ds.queries):
                found, _, st, _ = co.search(q)
                rec.append(recall_at_k(found, self.gt[qi]))
                nodes.append(st.nodes_contacted)
                rounds.append(st.rounds)
            return float(np.mean(rec)), float(np.mean(nodes)), float(np.mean(rounds))

    def test_adaptive_margin_controls_fanout(self):
        r = make_router("cluster", 4, self.ds.corpus)
        lo = self.run_adaptive(r, 4, margin=-10.0)    # never asks more: same as p=1
        hi = self.run_adaptive(r, 4, margin=10.0)     # always asks everyone: exact
        mid = self.run_adaptive(r, 4, margin=0.0)
        p1, _, _ = self.run_queries(r, 4, probe=1)
        self.assertEqual(lo[1], 1.0)
        self.assertAlmostEqual(lo[0], p1)
        self.assertEqual(hi[1], 4.0)
        self.assertAlmostEqual(hi[0], 1.0)
        self.assertTrue(lo[0] <= mid[0] <= hi[0])
        self.assertTrue(1.0 <= mid[1] <= 4.0)

    def test_ranked_shards_lists_every_shard_once(self):
        r = make_router("cluster", 4, self.ds.corpus)
        shards, best = r.ranked_shards(self.ds.queries[0])
        self.assertEqual(sorted(shards), [0, 1, 2, 3])
        self.assertEqual(best, sorted(best, reverse=True))
        self.assertEqual(shards[:2], r.route(self.ds.queries[0], 2))

    def test_incremental_recluster_keeps_old_clusters(self):
        import copy
        r = make_router("cluster", 4, self.ds.corpus)
        new = synthetic(1500, dim=DIM, n_topics=5, n_queries=10, seed=99).corpus
        allv = np.vstack([self.ds.corpus, new])
        r2 = copy.deepcopy(r).extend(new, allv)
        k_old = len(r.centroids)
        self.assertGreater(len(r2.centroids), k_old)
        np.testing.assert_array_equal(r2.cluster_to_shard[:k_old], r.cluster_to_shard)
        owner = r2.assign(allv, np.arange(len(allv)))
        self.assertEqual(np.bincount(owner, minlength=4).sum(), len(allv))


class TestReplication(Fixture):
    def test_replication_adds_border_copies_and_raises_recall(self):
        plain = make_router("cluster", 4, self.ds.corpus)
        rep = ClusterRouter(4, replicate_frac=0.2).fit(self.ds.corpus)
        rows, shards = rep.placements(self.ds.corpus, self.ids)
        n = len(self.ds.corpus)
        self.assertGreater(len(rows), n)                       # some extra copies
        self.assertLess(len(rows), int(n * 1.4))               # but not wildly many
        # primary placement is unchanged; extra copies never land on the same shard
        np.testing.assert_array_equal(shards[:n], plain.assign(self.ds.corpus, self.ids))
        self.assertTrue(np.all(shards[n:] != shards[:n][rows[n:]]))
        r0, _, s0 = self.run_queries(plain, 4, probe=1)
        r1, _, s1 = self.run_queries(rep, 4, probe=1)
        self.assertGreaterEqual(r1, r0)
        self.assertGreater(sum(s1), sum(s0))

    def test_merge_drops_duplicate_ids(self):
        rep = ClusterRouter(4, replicate_frac=0.3).fit(self.ds.corpus)
        with LocalCluster(4, DIM, mode="inprocess", backend="flat") as clients:
            co = Coordinator(rep, clients, k=10, probe=4)
            co.insert(self.ds.corpus, self.ids)
            for q in self.ds.queries[:20]:
                found = co.search(q)[0]
                self.assertEqual(len(found), len(set(found.tolist())))

    def test_no_replication_is_unchanged(self):
        r = ClusterRouter(4).fit(self.ds.corpus)
        rows, shards = r.placements(self.ds.corpus, self.ids)
        self.assertEqual(len(rows), len(self.ds.corpus))


@unittest.skipUnless(importlib.util.find_spec("grpc") and importlib.util.find_spec("grpc_tools"),
                     "grpcio not installed")
class TestGrpc(Fixture):
    def test_grpc_matches_inprocess(self):
        r = make_router("cluster", 2, self.ds.corpus)
        a = self.run_queries(r, 2, probe=1, mode="inprocess")
        b = self.run_queries(r, 2, probe=1, mode="grpc")
        self.assertAlmostEqual(a[0], b[0], places=6)
        self.assertEqual(a[2], b[2])


if __name__ == "__main__":
    unittest.main()
