"""Tests for the fixes that followed the 23 Oct 2026 review (docs/REVIEW_2026-10-23.md).

Each class names the review finding it guards:
  - inserts are not locked out by a steady stream of searches (RWLock)
  - efSearch belongs to one search call, not to the whole FAISS index
  - the FAISS backend - the one every experiment uses - really obeys efSearch
  - a shard's reply time does not include waiting on other shards
  - in-process shards are asked at the same time, like gRPC shards
  - a shard left over from an earlier run is detected, not silently reused
  - empty k-means clusters cannot leave a shard without a cluster
  - cluster_router.train_sample from config.yaml reaches k-means
  - the benchmark's new flags (--settle-s, --shuffle-settings) and work metric
"""
from __future__ import annotations

import importlib.util
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from vecshard import routers  # noqa: E402
from vecshard.clients import LocalShardClient, SearchResult, _GrpcPending  # noqa: E402
from vecshard.cluster import LocalCluster  # noqa: E402
from vecshard.coordinator import Coordinator  # noqa: E402
from vecshard.index import LocalIndex, RWLock, normalize  # noqa: E402
from vecshard.metrics import exact_topk, recall_at_k  # noqa: E402
from vecshard.routers import ClusterRouter, HashRouter  # noqa: E402

HAVE_FAISS = importlib.util.find_spec("faiss") is not None
HAVE_GRPC = bool(importlib.util.find_spec("grpc") and importlib.util.find_spec("grpc_tools"))
DIM = 48


def hard_data(n=12000, n_queries=150, seed=7):
    """Plain Gaussian vectors: no cluster structure, so a shallow HNSW search
    (small efSearch) really does miss neighbours."""
    rng = np.random.default_rng(seed)
    return (normalize(rng.normal(size=(n, DIM))), normalize(rng.normal(size=(n_queries, DIM))))


def mean_recall(search, queries, gt):
    return float(np.mean([recall_at_k(search(q), g) for q, g in zip(queries, gt)]))


class TestRWLockWriterNotStarved(unittest.TestCase):
    def test_writer_gets_in_while_readers_overlap(self):
        lock, stop, got = RWLock(), threading.Event(), threading.Event()

        def reader():
            while not stop.is_set():
                lock.acquire_read()
                time.sleep(0.004)       # 4 readers x 4 ms: the read count never reaches zero
                lock.release_read()     # unless new readers wait for the writer

        def writer():
            lock.acquire_write()
            got.set()
            lock.release_write()

        readers = [threading.Thread(target=reader, daemon=True) for _ in range(4)]
        for t in readers:
            t.start()
        time.sleep(0.05)
        threading.Thread(target=writer, daemon=True).start()
        ok = got.wait(timeout=2.0)
        stop.set()
        for t in readers:
            t.join(timeout=2.0)
        self.assertTrue(ok, "insert was still locked out after 2 s of continuous searches")

    def test_readers_run_again_after_the_writer(self):
        lock = RWLock()
        lock.acquire_write()
        lock.release_write()
        lock.acquire_read()
        lock.acquire_read()             # two readers at once is still allowed
        lock.release_read()
        lock.release_read()
        self.assertEqual(lock._writers_waiting, 0)


@unittest.skipUnless(HAVE_FAISS, "faiss not installed")
class TestFaissEfSearch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.corpus, cls.queries = hard_data()
        cls.gt = exact_topk(cls.corpus, cls.queries, 10)
        cls.index = LocalIndex(DIM, backend="faiss", M=8, ef_construction=40, ef_search=64)
        cls.index.add(cls.corpus, np.arange(len(cls.corpus), dtype=np.int64))

    def recall(self, ef):
        return mean_recall(lambda q: self.index.search(q, 10, ef)[0], self.queries, self.gt)

    def test_recall_rises_with_ef_search(self):
        low, high = self.recall(10), self.recall(256)
        self.assertLess(low, high - 0.02, "efSearch has no effect on the FAISS backend")
        self.assertGreater(high, 0.85)

    def test_default_ef_is_used_when_none_is_given(self):
        for q in self.queries[:20]:
            np.testing.assert_array_equal(self.index.search(q, 10)[0], self.index.search(q, 10, 64)[0])

    def test_mixed_ef_values_in_parallel_do_not_interfere(self):
        """The review saw 1 wrong answer in 4,800 when two efSearch values ran at
        the same time, because the value was stored on the shared index."""
        want = {ef: [self.index.search(q, 10, ef)[0] for q in self.queries] for ef in (10, 256)}
        wrong = []

        def worker(ef):
            for _ in range(4):
                for i, q in enumerate(self.queries):
                    if not np.array_equal(self.index.search(q, 10, ef)[0], want[ef][i]):
                        wrong.append((ef, i))

        threads = [threading.Thread(target=worker, args=(ef,)) for ef in (10, 256, 10, 256)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(wrong, [])


@unittest.skipUnless(HAVE_FAISS and HAVE_GRPC, "faiss or grpcio not installed")
class TestFaissEfSearchOverGrpc(unittest.TestCase):
    def test_ef_search_reaches_the_shard_processes(self):
        corpus, queries = hard_data()
        gt = exact_topk(corpus, queries, 10)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as logs, \
                LocalCluster(2, DIM, mode="grpc", backend="faiss", M=8, ef_construction=40,
                             base_port=50171, log_dir=logs) as clients:
            co = Coordinator(HashRouter(2), clients, k=10)
            co.insert(corpus, np.arange(len(corpus), dtype=np.int64), durable=False)
            rec = {}
            for ef in (10, 256):
                co.ef = ef
                rec[ef] = mean_recall(lambda q: co.search(q)[0], queries, gt)
            # Queries from several client threads at once, like a throughput run.
            co.ef = 256
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=8) as pool:
                par = list(pool.map(lambda q: co.search(q)[0], queries))
            rec_par = float(np.mean([recall_at_k(i, g) for i, g in zip(par, gt)]))
        self.assertLess(rec[10], rec[256] - 0.02)
        self.assertGreater(rec[256], 0.85)
        self.assertAlmostEqual(rec_par, rec[256], places=6)


class _FakeFuture:
    """A gRPC-like future whose reply 'arrives' the moment it is created."""

    class _Reply:
        ids, scores, search_ms = [1, 2], [0.9, 0.8], 0.25

        @staticmethod
        def ByteSize():
            return 40

    def add_done_callback(self, fn):
        fn(self)

    def result(self):
        return self._Reply()


class TestReplyTimeIsPerShard(unittest.TestCase):
    def test_rpc_ms_stops_when_the_reply_arrives_not_when_it_is_collected(self):
        pending = _GrpcPending(3, _FakeFuture(), time.perf_counter(), sent=100)
        time.sleep(0.08)                 # the coordinator is busy collecting other shards
        r = pending.result()
        self.assertLess(r.rpc_ms, 40.0)
        self.assertEqual((r.shard, r.bytes_sent, r.bytes_recv), (3, 100, 40))
        self.assertEqual(r.ids.tolist(), [1, 2])

    def test_falls_back_to_now_if_the_callback_has_not_run(self):
        class Late(_FakeFuture):
            def add_done_callback(self, fn):
                pass
        r = _GrpcPending(0, Late(), time.perf_counter(), sent=1).result()
        self.assertGreaterEqual(r.rpc_ms, 0.0)


class _SlowCore:
    storage = "memory"

    def search(self, query, k, ef):
        time.sleep(0.15)
        return np.array([1], np.int64), np.array([0.5], np.float32), 150.0


class TestInProcessFanOutIsParallel(unittest.TestCase):
    def test_four_slow_shards_take_about_one_shard_time(self):
        clients = [LocalShardClient(i, _SlowCore()) for i in range(4)]
        co = Coordinator(HashRouter(4), clients, k=10)
        t0 = time.perf_counter()
        _, _, st, shards = co.search(np.ones(DIM, np.float32))
        took = time.perf_counter() - t0
        self.assertEqual(shards, [0, 1, 2, 3])
        self.assertLess(took, 0.45, "shards were asked one after another (4 x 0.15 s)")
        self.assertLess(st.slowest_shard_ms, 400.0)

    def test_sum_index_ms_adds_every_shard(self):
        clients = [LocalShardClient(i, _SlowCore()) for i in range(3)]
        st = Coordinator(HashRouter(3), clients, k=10).search(np.ones(DIM, np.float32))[2]
        self.assertAlmostEqual(st.sum_index_ms, 450.0)
        self.assertAlmostEqual(st.max_index_ms, 150.0)


@unittest.skipUnless(HAVE_GRPC, "grpcio not installed")
class TestLeftoverShardIsDetected(unittest.TestCase):
    def test_second_cluster_on_a_busy_port_refuses_to_start(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as logs:
            first = LocalCluster(1, DIM, mode="grpc", backend="flat", base_port=50181,
                                 log_dir=Path(logs) / "a")
            clients = first.start()
            try:
                clients[0].insert(np.ones((3, DIM), np.float32), np.arange(3), durable=False)
                second = LocalCluster(1, DIM, mode="grpc", backend="flat", base_port=50181,
                                      log_dir=Path(logs) / "b")
                with self.assertRaisesRegex(RuntimeError, "different shard process|exited"):
                    second.start()
                self.assertEqual(second.procs, [])            # its own process was cleaned up
                self.assertEqual(clients[0].count(), 3)       # the first cluster was not touched
            finally:
                first.stop()

    def test_own_shards_report_the_token(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as logs, \
                LocalCluster(1, DIM, mode="grpc", backend="flat", base_port=50183,
                             log_dir=logs) as clients:
            self.assertEqual(len(clients[0].instance()), 32)


class TestPackSpreadsEmptyClusters(unittest.TestCase):
    def test_no_shard_is_left_without_a_cluster(self):
        mapping = ClusterRouter(3)._pack(np.array([10, 0, 0, 0, 0, 0]))
        self.assertEqual(sorted(set(mapping.tolist())), [0, 1, 2])

    def test_non_empty_clusters_are_packed_exactly_as_before(self):
        def old_pack(sizes, n):
            load, mapping = np.zeros(n, np.int64), np.zeros(len(sizes), np.int64)
            for c in np.argsort(-sizes):
                s = int(np.argmin(load))
                mapping[c] = s
                load[s] += sizes[c]
            return mapping

        rng = np.random.default_rng(1)
        for _ in range(200):
            n = int(rng.choice([2, 4, 8]))
            sizes = rng.integers(1, 5000, 8 * n)
            np.testing.assert_array_equal(ClusterRouter(n)._pack(sizes), old_pack(sizes, n))


class TestTrainSampleIsPassedThrough(unittest.TestCase):
    def test_make_router_hands_train_sample_to_fit(self):
        with mock.patch.object(ClusterRouter, "fit", autospec=True,
                               side_effect=lambda self, train, sample_size=100_000: self) as fit:
            routers.make_router("cluster", 2, np.zeros((10, 4), np.float32), train_sample=1234)
        self.assertEqual(fit.call_args.kwargs["sample_size"], 1234)

    def test_smaller_sample_changes_nothing_else(self):
        rng = np.random.default_rng(0)
        x = rng.normal(size=(600, 8)).astype(np.float32)
        r = routers.make_router("cluster", 2, x, over_factor=2, train_sample=200)
        self.assertEqual(len(r.centroids), 4)
        self.assertEqual(int(r.cluster_sizes.sum()), 600)   # sizes still counted on all vectors


class TestBenchmarkFlags(unittest.TestCase):
    def setUp(self):
        import run_benchmark as rb
        import yaml
        self.rb = rb
        self.cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))

    def test_flags_reach_the_config(self):
        a = self.rb.build_parser().parse_args(["--settle-s", "5", "--shuffle-settings"])
        cfg = self.rb.apply_overrides(self.cfg, a)
        self.assertEqual(cfg["settle_s"], 5.0)
        self.assertTrue(cfg["shuffle_settings"])

    def test_off_by_default(self):
        cfg = self.rb.apply_overrides(self.cfg, self.rb.build_parser().parse_args([]))
        self.assertNotIn("settle_s", cfg)
        self.assertNotIn("shuffle_settings", cfg)

    def test_settle_asks_every_shard_and_restores_the_setting(self):
        asked = []

        class Co:
            probe, adaptive_margin = 1, 0.05

            def search(self, q):
                asked.append((self.probe, self.adaptive_margin))

        class Ex:
            class ds:
                queries = np.zeros((7, 4), np.float32)

        co = Co()
        self.rb.settle(co, Ex, n=4, seconds=0.0)
        self.assertEqual(asked, [(4, None)] * 7)
        self.assertEqual((co.probe, co.adaptive_margin), (1, 0.05))


if __name__ == "__main__":
    unittest.main()
