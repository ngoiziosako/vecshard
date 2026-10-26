"""Pins the coordinator: top-k merge, query stats, adaptive probing rounds and insert() placement."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vecshard.clients import SearchResult, _Done  # noqa: E402
from vecshard.cluster import LocalCluster  # noqa: E402
from vecshard.coordinator import Coordinator  # noqa: E402
from vecshard.data import synthetic  # noqa: E402
from vecshard.routers import ClusterRouter, HashRouter  # noqa: E402


def res(ids, scores, shard=0, sent=10, recv=20, rpc=1.0, idx=0.5):
    return SearchResult(shard, np.array(ids, np.int64), np.array(scores, np.float32),
                        search_ms=idx, rpc_ms=rpc, bytes_sent=sent, bytes_recv=recv)


class FakeClient:
    """A shard with a fixed answer list; records what it was asked and what was inserted."""

    def __init__(self, shard_id, ids=(), scores=(), sent=10, recv=20, rpc=1.0, idx=0.5):
        self.shard_id = shard_id
        self.ids, self.scores = list(ids), list(scores)
        self.sent, self.recv, self.rpc, self.idx = sent, recv, rpc, idx
        self.asked = []           # (k, ef) per search
        self.inserted = []        # (ids list, durable) per insert call

    def search_async(self, query, k, ef):
        self.asked.append((k, ef))
        return _Done(res(self.ids[:k], self.scores[:k], self.shard_id, self.sent, self.recv,
                         self.rpc, self.idx))

    def insert(self, vectors, ids, durable=True):
        self.inserted.append((np.asarray(ids).tolist(), durable, len(vectors)))
        return len(ids), 1.5, 0.25

    def count(self):
        return sum(len(i[0]) for i in self.inserted)


class FakeRouter:
    def __init__(self, route=None, ranked=None, best=None, owner=None, placements=None):
        self._route, self._ranked, self._best = route, ranked, best
        self._owner = owner
        if placements is not None:
            self.placements = lambda v, i: placements

    def route(self, query, p=None):
        return list(self._route)

    def ranked_shards(self, query):
        return list(self._ranked), list(self._best)

    def assign(self, vectors, ids):
        return np.asarray(self._owner, np.int64)


class TestMerge(unittest.TestCase):
    """_merge: dedups ids across shards, keeps the k best scores, best first; ties go to lowest position."""

    def setUp(self):
        self.co = Coordinator(None, [], k=3)

    def check(self, results, ids, scores):
        got_ids, got_scores = self.co._merge(results)
        self.assertEqual(got_ids.tolist(), ids)
        np.testing.assert_allclose(got_scores, np.array(scores, np.float32))
        return got_ids, got_scores

    def test_top_k_in_descending_order(self):
        self.check([res([1, 2, 3], [0.9, 0.3, 0.5]), res([4, 5], [0.8, 0.1])],
                   [1, 4, 3], [0.9, 0.8, 0.5])

    def test_fewer_than_k(self):
        self.check([res([4, 2], [0.2, 0.9])], [2, 4], [0.9, 0.2])
        self.check([res([7], [0.1]), res([], [])], [7], [0.1])

    def test_exactly_k_single_result_is_sorted(self):
        self.check([res([4, 2, 9], [0.2, 0.9, 0.5])], [2, 9, 4], [0.9, 0.5, 0.2])

    def test_empty(self):
        ids, scores = self.check([], [], [])
        self.assertEqual(ids.dtype, np.int64)
        self.assertEqual(scores.dtype, np.float32)

    def test_duplicates_across_shards_are_dropped(self):
        # id 1 comes back from two shards (boundary replication)
        self.check([res([3, 1], [0.7, 0.9]), res([1, 2], [0.9, 0.8])], [1, 2, 3], [0.9, 0.8, 0.7])

    def test_duplicates_make_room_for_next_best(self):
        self.check([res([1, 2, 3], [0.9, 0.8, 0.7]), res([1, 2, 5], [0.9, 0.8, 0.6])],
                   [1, 2, 3], [0.9, 0.8, 0.7])
        co = Coordinator(None, [], k=4)
        ids, _ = co._merge([res([1, 2, 3], [0.9, 0.8, 0.7]), res([1, 2, 5], [0.9, 0.8, 0.6])])
        self.assertEqual(ids.tolist(), [1, 2, 3, 5])

    def test_single_result_is_not_deduplicated(self):
        # dedup only runs when more than one shard answered
        self.check([res([4, 4, 9], [0.2, 0.2, 0.5])], [9, 4, 4], [0.5, 0.2, 0.2])

    def test_ties_pinned(self):
        # all equal scores: the earliest entries (lowest ids after dedup sort) win
        self.check([res([5, 6, 7], [0.5] * 3), res([8, 9], [0.5] * 2)], [5, 6, 7], [0.5] * 3)
        self.check([res([5, 6, 7, 8], [0.5] * 4)], [5, 6, 7], [0.5] * 3)
        self.check([res([1, 2], [0.9, 0.5]), res([3, 4], [0.5, 0.5])], [1, 2, 3], [0.9, 0.5, 0.5])


class TestSearchStats(unittest.TestCase):
    """search(): asks exactly the routed shards and sums bytes / counts messages from their replies."""

    def test_stats_for_fixed_route(self):
        clients = [FakeClient(0, [1, 2], [0.9, 0.1], sent=10, recv=20, rpc=2.0, idx=0.3),
                   FakeClient(1, [3, 4], [0.5, 0.4], sent=11, recv=21, rpc=5.0, idx=0.7),
                   FakeClient(2, [5], [0.99], sent=12, recv=22, rpc=9.0, idx=0.9)]
        co = Coordinator(FakeRouter(route=[1, 0]), clients, k=3, ef_search=33, probe=2)
        ids, scores, st, shards = co.search(np.zeros(4, np.float32))
        self.assertEqual(ids.tolist(), [1, 3, 4])
        self.assertEqual(shards, [1, 0])
        self.assertEqual(st.nodes_contacted, 2)
        self.assertEqual(st.messages, 4)
        self.assertEqual(st.bytes_sent, 21)
        self.assertEqual(st.bytes_recv, 41)
        self.assertEqual(st.slowest_shard_ms, 5.0)
        self.assertAlmostEqual(st.max_index_ms, 0.7, places=6)
        self.assertEqual(st.rounds, 1)
        self.assertEqual(clients[0].asked, [(3, 33)])
        self.assertEqual(clients[1].asked, [(3, 33)])
        self.assertEqual(clients[2].asked, [])
        for f in ("route_ms", "fanout_ms", "merge_ms", "total_ms"):
            self.assertGreaterEqual(getattr(st, f), 0.0)

    def test_default_parameters(self):
        co = Coordinator(None, [])
        self.assertEqual((co.k, co.ef, co.probe, co.adaptive_margin, co.max_probe),
                         (10, 64, 1, None, None))


class TestAdaptiveSearch(unittest.TestCase):
    """Adaptive probing: round 2 asks shards whose best centroid sim + margin >= first shard's k-th score."""

    def make(self, margin, max_probe=None, first=([10, 11, 12], [0.9, 0.8, 0.7])):
        self.clients = [FakeClient(0, *first),
                        FakeClient(1, [20, 21, 22], [0.85, 0.75, 0.1]),
                        FakeClient(2, [30, 31, 32], [0.95, 0.2, 0.1])]
        router = FakeRouter(ranked=[0, 1, 2], best=[0.95, 0.72, 0.5])
        return Coordinator(router, self.clients, k=3, adaptive_margin=margin, max_probe=max_probe)

    def run_case(self, margin, max_probe=None, **kw):
        ids, _, st, shards = self.make(margin, max_probe, **kw).search(np.zeros(4, np.float32))
        return ids.tolist(), st, shards

    def test_margin_zero_adds_one_shard(self):
        ids, st, shards = self.run_case(0.0)      # 0.72 >= 0.7, 0.5 < 0.7
        self.assertEqual(shards, [0, 1])
        self.assertEqual((st.rounds, st.nodes_contacted, st.messages), (2, 2, 4))
        self.assertEqual(ids, [10, 20, 11])
        self.assertEqual(st.bytes_sent, 20)

    def test_negative_margin_stays_on_one_shard(self):
        ids, st, shards = self.run_case(-0.05)    # 0.67 < 0.7
        self.assertEqual(shards, [0])
        self.assertEqual((st.rounds, st.nodes_contacted, st.messages), (1, 1, 2))
        self.assertEqual(ids, [10, 11, 12])
        self.assertEqual(self.clients[1].asked, [])

    def test_big_margin_asks_everyone(self):
        ids, st, shards = self.run_case(0.25)
        self.assertEqual(shards, [0, 1, 2])
        self.assertEqual((st.rounds, st.nodes_contacted), (2, 3))
        self.assertEqual(ids, [30, 10, 20])

    def test_max_probe_limits_second_round(self):
        _, st, shards = self.run_case(0.25, max_probe=2)
        self.assertEqual(shards, [0, 1])
        self.assertEqual(st.nodes_contacted, 2)
        _, st, shards = self.run_case(0.25, max_probe=1)
        self.assertEqual(shards, [0])
        self.assertEqual(st.rounds, 1)

    def test_fewer_than_k_answers_asks_all(self):
        # first shard returns only 2 of k=3 -> k-th score is -inf -> every other shard is asked
        _, st, shards = self.run_case(-10.0, first=([10, 11], [0.9, 0.8]))
        self.assertEqual(shards, [0, 1, 2])
        self.assertEqual(st.rounds, 2)

    def test_search_dispatches_to_adaptive_only_when_margin_set(self):
        co = self.make(None)
        co.router._route = [2]
        _, _, st, shards = co.search(np.zeros(4, np.float32))
        self.assertEqual(shards, [2])


class TestInsert(unittest.TestCase):
    """insert(): uses router.placements when present (copies), else assign(); batches per shard."""

    def test_without_placements_uses_assign(self):
        clients = [FakeClient(0), FakeClient(1), FakeClient(2)]
        router = FakeRouter(owner=[1, 0, 1, 1, 0])
        co = Coordinator(router, clients)
        vecs = np.zeros((5, 4), np.float32)
        out = co.insert(vecs, np.array([10, 11, 12, 13, 14]), durable=False, batch=2)
        self.assertEqual(out["per_shard"], [2, 3, 0])
        self.assertEqual(out["n"], 5)
        self.assertEqual(clients[0].inserted, [([11, 14], False, 2)])
        self.assertEqual(clients[1].inserted, [([10, 12], False, 2), ([13], False, 1)])
        self.assertEqual(clients[2].inserted, [])
        self.assertEqual(out["index_ms"], 1.5 * 3)
        self.assertEqual(out["store_ms"], 0.25 * 3)
        self.assertEqual(set(out), {"n", "route_ms", "index_ms", "store_ms", "wall_ms", "per_shard"})

    def test_with_placements_stores_copies(self):
        clients = [FakeClient(0), FakeClient(1)]
        rows, shards = np.array([0, 1, 2, 0, 2]), np.array([0, 1, 1, 1, 0])
        co = Coordinator(FakeRouter(placements=(rows, shards)), clients)
        out = co.insert(np.zeros((3, 4), np.float32), np.array([100, 101, 102]))
        self.assertEqual(out["per_shard"], [2, 3])
        self.assertEqual(out["n"], 3)                            # vectors, not copies
        self.assertEqual(clients[0].inserted, [([100, 102], True, 2)])
        self.assertEqual(clients[1].inserted, [([101, 102, 100], True, 3)])

    def test_real_cluster_hash_and_replicated_cluster(self):
        ds = synthetic(2000, dim=16, n_topics=8, n_queries=5, seed=4)
        ids = np.arange(2000, dtype=np.int64)
        h = HashRouter(3)
        with LocalCluster(3, 16, mode="inprocess", backend="flat") as clients:
            co = Coordinator(h, clients)
            out = co.insert(ds.corpus, ids)
            expected = np.bincount(h.assign(None, ids), minlength=3).tolist()
            self.assertEqual(out["per_shard"], expected)
            self.assertEqual(co.shard_sizes(), expected)
        r = ClusterRouter(3, replicate_frac=0.2).fit(ds.corpus)
        rows, shards = r.placements(ds.corpus, ids)
        with LocalCluster(3, 16, mode="inprocess", backend="flat") as clients:
            co = Coordinator(r, clients)
            out = co.insert(ds.corpus, ids)
            self.assertEqual(out["n"], 2000)
            self.assertEqual(sum(out["per_shard"]), 2000 + 400)   # floor(0.2*1999)+1 extra copies
            self.assertEqual(out["per_shard"], np.bincount(shards, minlength=3).tolist())
            self.assertEqual(co.shard_sizes(), out["per_shard"])


if __name__ == "__main__":
    unittest.main()
