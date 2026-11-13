"""Tests against a real PostgreSQL server (skipped if none is reachable).

    python scripts/pg.py start
    python -m unittest tests.test_postgres -v

Uses VECSHARD_TEST_PG_DSN if set, otherwise the project's own server on
localhost:5440. Test databases are named vecshard_test_<n>.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vecshard.cluster import LocalCluster  # noqa: E402
from vecshard.coordinator import Coordinator  # noqa: E402
from vecshard.data import synthetic  # noqa: E402
from vecshard.metrics import exact_topk, recall_at_k  # noqa: E402
from vecshard.routers import HashRouter, make_router  # noqa: E402

# Shard logs of test clusters go to the temp folder, not over the real results/logs/.
TEST_LOGS = Path(tempfile.gettempdir()) / "vecshard_test_logs"

DSN = os.environ.get("VECSHARD_TEST_PG_DSN",
                     "postgresql://postgres@localhost:5440/vecshard_test_{shard}")
DIM = 32


def pg_state():
    """(reachable, has_pgvector)"""
    try:
        import psycopg
        from vecshard.storage import ensure_database
        dsn = DSN.format(shard=0)
        ensure_database(dsn)
        with psycopg.connect(dsn, connect_timeout=3) as c:
            ok = c.execute("SELECT 1 FROM pg_available_extensions WHERE name='vector'").fetchone()
        return True, ok is not None
    except Exception:
        return False, False


REACHABLE, HAS_VECTOR = pg_state()


@unittest.skipUnless(REACHABLE, f"no PostgreSQL at {DSN}")
class PgBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ds = synthetic(4000, dim=DIM, n_topics=15, n_queries=60, seed=3)
        cls.ids = np.arange(len(cls.ds.corpus), dtype=np.int64)
        cls.gt = exact_topk(cls.ds.corpus, cls.ds.queries, 10)

    def count_rows(self, shard: int) -> int:
        import psycopg
        with psycopg.connect(DSN.format(shard=shard)) as c:
            return c.execute(f"SELECT count(*) FROM shard_{shard}_vectors").fetchone()[0]


class TestDurableStore(PgBase):
    """In-memory index answers queries; PostgreSQL holds the durable copy."""

    def test_every_vector_lands_in_its_shard_database(self):
        with LocalCluster(3, DIM, mode="inprocess", backend="flat", pg_dsn=DSN) as clients:
            co = Coordinator(HashRouter(3), clients, k=10, probe=3)
            co.insert(self.ds.corpus, self.ids, durable=True)
            sizes = co.shard_sizes()
            self.assertTrue(clients[0].storage().startswith("postgres-"))
        self.assertEqual(sizes, [self.count_rows(s) for s in range(3)])
        self.assertEqual(sum(sizes), len(self.ds.corpus))

    def test_shard_process_recovers_after_crash(self):
        """Kill a real shard process, restart it with --recover, get identical answers."""
        port = 50261
        cmd = [sys.executable, "-m", "vecshard.shard", "--shard-id", "0", "--port", str(port),
               "--dim", str(DIM), "--backend", "flat", "--pg-dsn", DSN.format(shard=0)]
        from vecshard.clients import GrpcShardClient

        def start(extra):
            p = subprocess.Popen(cmd + extra, cwd=ROOT, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
            c = GrpcShardClient(0, f"127.0.0.1:{port}")
            c.wait_ready(timeout=30)
            for _ in range(100):
                try:
                    c.count()
                    return p, c
                except Exception:
                    time.sleep(0.2)
            raise RuntimeError("shard did not start")

        p, c = start([])
        try:
            c.insert(self.ds.corpus, self.ids, durable=True)
            before = [c.search_async(q, 10, 64).result().ids.tolist() for q in self.ds.queries[:20]]
        finally:
            c.close()
            p.kill()                       # crash: no clean shutdown
            p.wait()
        p, c = start(["--recover"])
        try:
            self.assertEqual(c.count(), len(self.ds.corpus))
            after = [c.search_async(q, 10, 64).result().ids.tolist() for q in self.ds.queries[:20]]
            self.assertEqual(before, after)
            self.assertTrue(c.storage().startswith("postgres-"))
        finally:
            c.close()
            p.terminate()
            p.wait()


@unittest.skipUnless(HAS_VECTOR, "pgvector extension not installed")
class TestPgVectorBackend(PgBase):
    """Search runs inside PostgreSQL: SQL against pgvector's HNSW index."""

    def test_queries_use_the_hnsw_index_and_find_neighbours(self):
        from vecshard.storage import PgVectorIndex
        r = make_router("cluster", 2, self.ds.corpus)
        with LocalCluster(2, DIM, mode="inprocess", backend="pgvector", pg_dsn=DSN,
                          ef_search=100) as clients:
            co = Coordinator(r, clients, k=10, probe=2)
            co.insert(self.ds.corpus, self.ids)
            co.finalize()
            rec = [recall_at_k(co.search(q)[0], g) for q, g in zip(self.ds.queries, self.gt)]
            idx: PgVectorIndex = clients[0].core.index
            plan = idx.explain(self.ds.queries[0])
            self.assertEqual(clients[0].storage(), "postgres-pgvector-index")
        self.assertIn("shard_0_hnsw", plan, plan)            # Index Scan using the HNSW index
        self.assertGreater(float(np.mean(rec)), 0.9)

    def test_streaming_inserts_after_index_build_are_searchable(self):
        with LocalCluster(1, DIM, mode="inprocess", backend="pgvector", pg_dsn=DSN) as clients:
            co = Coordinator(HashRouter(1), clients, k=5, probe=1)
            co.insert(self.ds.corpus[:2000], self.ids[:2000])
            co.finalize()
            new = self.ds.corpus[2000:2001]
            co.insert(new, np.array([999_999]))                # goes into the live HNSW index
            found = co.search(new[0])[0]
        self.assertEqual(int(found[0]), 999_999)

    def test_grpc_shards_with_pgvector(self):
        with LocalCluster(2, DIM, mode="grpc", backend="pgvector", pg_dsn=DSN,
                          base_port=50271,
                          log_dir=TEST_LOGS) as clients:
            co = Coordinator(HashRouter(2), clients, k=10, probe=2)
            co.insert(self.ds.corpus, self.ids)
            co.finalize()
            rec = [recall_at_k(co.search(q)[0], g) for q, g in zip(self.ds.queries[:30], self.gt[:30])]
            self.assertEqual(sum(co.shard_sizes()), len(self.ds.corpus))
        self.assertGreater(float(np.mean(rec)), 0.9)


if __name__ == "__main__":
    unittest.main()
