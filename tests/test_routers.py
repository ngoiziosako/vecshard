"""Pins router placement: splitmix64 hash values, replication copies, save/load and extend()."""
from __future__ import annotations

import copy
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vecshard.data import synthetic  # noqa: E402
from vecshard.index import normalize  # noqa: E402
from vecshard.routers import ClusterRouter, HashRouter, make_router, splitmix64  # noqa: E402

DIM = 16
N_VEC = 3000


class TestHashRouter(unittest.TestCase):
    """HashRouter: fixed ids always go to the same shard (splitmix64 % N); queries ask everyone."""

    def test_splitmix64_pinned_values(self):
        x = np.array([0, 1, 2, 3, 12345, 2 ** 40], dtype=np.int64)
        got = [int(v) for v in splitmix64(x)]
        self.assertEqual(got, [0xE220A8397B1DCDAF, 0x910A2DEC89025CC1, 0x975835DE1C9756CE,
                               0x1D0B14E4DB018FED, 0x22118258A9D111A0, 0x1FDD7128F310C389])
        self.assertEqual(splitmix64(x).dtype, np.uint64)

    def test_assign_pinned_shards(self):
        ids = np.arange(16)
        expected = {
            2: [1, 1, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 1, 1, 0, 1],
            3: [1, 2, 1, 0, 1, 2, 2, 0, 1, 1, 1, 0, 0, 1, 2, 2],
            4: [3, 1, 2, 1, 2, 2, 0, 3, 2, 0, 2, 1, 3, 3, 2, 1],
            8: [7, 1, 6, 5, 2, 2, 0, 7, 6, 4, 2, 5, 3, 7, 6, 5],
        }
        for n, exp in expected.items():
            got = HashRouter(n).assign(None, ids)          # vectors are ignored
            self.assertEqual(got.tolist(), exp, f"N={n}")
            self.assertEqual(got.dtype, np.int64)

    def test_assign_is_deterministic_and_ignores_vectors(self):
        ids = np.arange(500)
        a = HashRouter(4).assign(np.zeros((500, 3)), ids)
        b = HashRouter(4).assign(np.ones((500, 3)), ids)
        np.testing.assert_array_equal(a, b)

    def test_negative_ids_wrap(self):
        self.assertEqual(HashRouter(4).assign(None, np.array([-1, -2])).tolist(), [0, 1])

    def test_route_and_describe(self):
        r = HashRouter(3)
        self.assertEqual(r.route(np.zeros(4)), [0, 1, 2])
        self.assertEqual(r.route(np.zeros(4), 1), [0, 1, 2])   # p is ignored
        self.assertEqual(r.describe(), {"strategy": "hash", "n_shards": 3})
        self.assertFalse(hasattr(r, "placements"))
        self.assertEqual(r.name, "hash")


class ClusterFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ds = synthetic(N_VEC, dim=DIM, n_topics=12, n_queries=50, seed=3)
        cls.ids = np.arange(N_VEC, dtype=np.int64)
        cls.plain = ClusterRouter(4).fit(cls.ds.corpus)
        cls.rep = {f: ClusterRouter(4, replicate_frac=f).fit(cls.ds.corpus) for f in (0.1, 0.2)}


class TestClusterPlacements(ClusterFixture):
    """placements(): one primary copy per vector + replicate_frac*n border copies on another shard."""

    def test_extra_copy_count_matches_replicate_frac(self):
        for frac, r in self.rep.items():
            rows, shards = r.placements(self.ds.corpus, self.ids)
            extra = len(rows) - N_VEC
            # gap cut-off = quantile(gap, frac) on this same data: floor(frac*(n-1)) + 1 copies
            self.assertEqual(extra, int(np.floor(frac * (N_VEC - 1))) + 1, f"frac={frac}")
            self.assertEqual(len(rows), len(shards))

    def test_primary_unchanged_and_extra_on_other_shard(self):
        expected_primary = self.plain.assign(self.ds.corpus, self.ids)
        for frac, r in self.rep.items():
            rows, shards = r.placements(self.ds.corpus, self.ids)
            np.testing.assert_array_equal(rows[:N_VEC], np.arange(N_VEC))
            np.testing.assert_array_equal(shards[:N_VEC], expected_primary)
            self.assertTrue(np.all(shards[N_VEC:] != shards[rows[N_VEC:]]))
            self.assertEqual(len(np.unique(rows[N_VEC:])), len(rows) - N_VEC)  # at most 2 copies
            self.assertTrue(np.all(np.diff(rows[N_VEC:]) > 0))                # extras in row order
            self.assertEqual(shards.dtype, np.int64)

    def test_replicate_gap_learned_only_when_replicating(self):
        self.assertEqual(self.plain.replicate_gap, -1.0)
        self.assertEqual(self.plain.replicate_frac, 0.0)
        g1, g2 = self.rep[0.1].replicate_gap, self.rep[0.2].replicate_gap
        self.assertGreater(g1, 0.0)
        self.assertGreater(g2, g1)
        self.assertIsInstance(g1, float)

    def test_no_replication_gives_one_copy(self):
        rows, shards = self.plain.placements(self.ds.corpus, self.ids)
        np.testing.assert_array_equal(rows, np.arange(N_VEC))
        np.testing.assert_array_equal(shards, self.plain.assign(self.ds.corpus, self.ids))

    def test_unseen_vectors_use_learned_gap(self):
        r = self.rep[0.2]
        q = self.ds.queries
        rows, shards = r.placements(q, np.arange(len(q)))
        _, _, gap = r._two_shards(normalize(q))
        self.assertEqual(len(rows) - len(q), int((gap <= r.replicate_gap).sum()))

    def test_make_router_passes_replicate_frac(self):
        r = make_router("cluster", 4, self.ds.corpus, replicate_frac=0.2)
        self.assertEqual(r.replicate_frac, 0.2)
        self.assertAlmostEqual(r.replicate_gap, self.rep[0.2].replicate_gap, places=6)
        self.assertIsInstance(make_router("hash", 4), HashRouter)
        with self.assertRaises(ValueError):
            make_router("cluster", 4)
        with self.assertRaises(ValueError):
            make_router("range", 4, self.ds.corpus)

    def test_describe_keys(self):
        d = self.rep[0.2].describe()
        self.assertEqual(d["strategy"], "cluster")
        self.assertEqual(d["n_shards"], 4)
        self.assertEqual(d["n_clusters"], 32)        # over_factor 8 * 4 shards
        self.assertEqual(d["over_factor"], 8)
        self.assertEqual(d["replicate_frac"], 0.2)
        self.assertEqual(d["replicate_gap"], self.rep[0.2].replicate_gap)


class TestClusterSaveLoad(ClusterFixture):
    """save()/load() round-trips centroids, mapping, over_factor, replicate_frac and replicate_gap."""

    def roundtrip(self, r):
        with tempfile.TemporaryDirectory() as d:
            r.save(f"{d}/router.npz")
            return ClusterRouter.load(f"{d}/router.npz")

    def test_roundtrip_with_replication(self):
        r = self.rep[0.2]
        r2 = self.roundtrip(r)
        self.assertEqual(r2.n_shards, 4)
        self.assertEqual(r2.over_factor, 8)
        self.assertEqual(r2.replicate_frac, 0.2)
        self.assertEqual(r2.replicate_gap, r.replicate_gap)
        np.testing.assert_array_equal(r2.centroids, r.centroids)
        np.testing.assert_array_equal(r2.cluster_to_shard, r.cluster_to_shard)
        a, b = r.placements(self.ds.corpus, self.ids), r2.placements(self.ds.corpus, self.ids)
        np.testing.assert_array_equal(a[0], b[0])
        np.testing.assert_array_equal(a[1], b[1])
        q = self.ds.queries[7]
        self.assertEqual(r.route(q, 2), r2.route(q, 2))
        self.assertEqual(r.ranked_shards(q), r2.ranked_shards(q))

    def test_roundtrip_without_replication(self):
        r2 = self.roundtrip(self.plain)
        self.assertEqual(r2.replicate_frac, 0.0)
        self.assertEqual(r2.replicate_gap, -1.0)
        rows, _ = r2.placements(self.ds.corpus, self.ids)
        self.assertEqual(len(rows), N_VEC)

    def test_custom_over_factor_survives(self):
        r = ClusterRouter(2, over_factor=3).fit(self.ds.corpus)
        r2 = self.roundtrip(r)
        self.assertEqual(r2.over_factor, 3)
        self.assertEqual(len(r2.centroids), 6)


class TestClusterExtend(ClusterFixture):
    """extend(): adds max(N, round(k_old*recent/all)) new clusters, keeps old ones and their shards."""

    def test_extend(self):
        new = synthetic(800, dim=DIM, n_topics=4, n_queries=5, seed=77).corpus
        allv = np.vstack([self.ds.corpus, new])
        old = self.plain
        r2 = copy.deepcopy(old).extend(new, allv)
        k_old = len(old.centroids)
        self.assertEqual(k_old, 32)
        k_new = max(4, int(round(k_old * len(new) / len(allv))))   # = 7
        self.assertEqual(len(r2.centroids), k_old + k_new)
        np.testing.assert_array_equal(r2.centroids[:k_old], old.centroids)
        np.testing.assert_array_equal(r2.cluster_to_shard[:k_old], old.cluster_to_shard)
        self.assertEqual(len(r2.cluster_to_shard), k_old + k_new)
        self.assertTrue(set(r2.cluster_to_shard.tolist()) <= {0, 1, 2, 3})
        self.assertEqual(int(r2.cluster_sizes.sum()), len(allv))
        self.assertEqual(len(r2.cluster_sizes), k_old + k_new)
        self.assertEqual(r2.centroids.dtype, np.float32)

    def test_extend_with_tiny_recent_adds_n_shards_clusters(self):
        new = synthetic(20, dim=DIM, n_topics=2, n_queries=2, seed=5).corpus
        allv = np.vstack([self.ds.corpus, new])
        r2 = copy.deepcopy(self.plain).extend(new, allv)
        self.assertEqual(len(r2.centroids), 32 + 4)   # at least n_shards new clusters


if __name__ == "__main__":
    unittest.main()
