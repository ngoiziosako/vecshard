"""PostgreSQL for one shard: durable storage, and optionally the search index itself.

Each shard uses its own database (DSN template "...:5440/vecshard_{shard}"), so
shards are as independent as separate nodes. The database is created on first
use if it does not exist.

Two roles, chosen by the shard's backend:

  PgStore      backend = faiss | hnswlib | flat
               PostgreSQL is the durable source of truth. The in-memory HNSW
               index answers queries; the shard rebuilds it from PostgreSQL after
               a restart (--recover). Writes use binary COPY. Works with or
               without the pgvector extension (falls back to bytea).

  PgVectorIndex  backend = pgvector
               PostgreSQL + pgvector IS the index: inserts go into a table with a
               pgvector HNSW index and every top-k query runs as SQL
               (ORDER BY embedding <#> query LIMIT k). "Search on an actual
               database" end to end.
"""
from __future__ import annotations

import threading
import time

import numpy as np


# ----------------------------------------------------------------- connections
def _conninfo(dsn: str, **overrides) -> str:
    from psycopg.conninfo import conninfo_to_dict, make_conninfo
    params = conninfo_to_dict(dsn)
    params.update(overrides)
    return make_conninfo(**params)


def ensure_database(dsn: str) -> None:
    """Create the target database if it does not exist yet."""
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import conninfo_to_dict

    dbname = conninfo_to_dict(dsn).get("dbname")
    if not dbname or dbname == "postgres":
        return
    with psycopg.connect(_conninfo(dsn, dbname="postgres"), autocommit=True) as admin:
        exists = admin.execute("SELECT 1 FROM pg_database WHERE datname = %s", (dbname,)).fetchone()
        if not exists:
            admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(dbname)))


def _connect(dsn: str, want_vector: bool):
    """Open an autocommit connection; returns (conn, has_pgvector)."""
    import psycopg

    conn = psycopg.connect(dsn, autocommit=True)
    has_vector = False
    if want_vector:
        try:
            conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
            from pgvector.psycopg import register_vector
            register_vector(conn)
            has_vector = True
        except psycopg.Error:
            pass
    return conn, has_vector


def _to_numpy(v) -> np.ndarray:
    """pgvector returns its own Vector type (or a list on older versions)."""
    if hasattr(v, "to_numpy"):
        v = v.to_numpy()
    return np.asarray(v, dtype=np.float32)


# --------------------------------------------------------------- durable store
class PgStore:
    def __init__(self, dsn: str, shard_id: int, dim: int) -> None:
        ensure_database(dsn)
        self.dsn, self.dim = dsn, dim
        self.table = f"shard_{shard_id}_vectors"
        self.conn, self.has_vector = _connect(dsn, want_vector=True)
        self._lock = threading.Lock()
        self._create()

    def _create(self) -> None:
        coltype = f"vector({self.dim})" if self.has_vector else "bytea"
        self.conn.execute(f"CREATE TABLE IF NOT EXISTS {self.table} "
                          f"(id bigint PRIMARY KEY, embedding {coltype} NOT NULL)")
        # An existing table decides the format (e.g. created before pgvector was installed).
        t = self.conn.execute(
            "SELECT format_type(atttypid, atttypmod) FROM pg_attribute "
            "WHERE attrelid = %s::regclass AND attname = 'embedding'", (self.table,)).fetchone()[0]
        self.as_bytes = not t.startswith("vector")

    @property
    def kind(self) -> str:
        return "bytea" if self.as_bytes else "pgvector"

    def write(self, vectors: np.ndarray, ids: np.ndarray) -> float:
        """Bulk write with binary COPY. Returns milliseconds."""
        vectors = np.ascontiguousarray(vectors, dtype=np.float32)
        t0 = time.perf_counter()
        with self._lock, self.conn.cursor() as cur:
            with cur.copy(f"COPY {self.table} (id, embedding) FROM STDIN WITH (FORMAT BINARY)") as copy:
                copy.set_types(["int8", "bytea" if self.as_bytes else "vector"])
                for i, v in zip(ids.tolist(), vectors):
                    copy.write_row((i, v.tobytes() if self.as_bytes else v))
        return (time.perf_counter() - t0) * 1000.0

    def count(self) -> int:
        with self._lock:
            return self.conn.execute(f"SELECT count(*) FROM {self.table}").fetchone()[0]

    def load_all(self, batch: int = 50_000):
        """Yield (vectors, ids) batches to rebuild the index after a restart."""
        import psycopg
        with psycopg.connect(self.dsn) as conn:
            if not self.as_bytes:
                from pgvector.psycopg import register_vector
                register_vector(conn)
            with conn.cursor(name=f"{self.table}_scan") as cur:
                cur.execute(f"SELECT id, embedding FROM {self.table} ORDER BY id")
                while True:
                    rows = cur.fetchmany(batch)
                    if not rows:
                        break
                    ids = np.array([r[0] for r in rows], dtype=np.int64)
                    if self.as_bytes:
                        vecs = np.frombuffer(b"".join(r[1] for r in rows), dtype=np.float32)
                        vecs = vecs.reshape(len(rows), self.dim)
                    else:
                        vecs = np.stack([_to_numpy(r[1]) for r in rows])
                    yield vecs, ids

    def truncate(self) -> None:
        """Start empty. Drop and recreate rather than TRUNCATE, so no index left
        behind by an earlier pgvector-backend run slows down every write."""
        with self._lock:
            self.conn.execute(f"DROP TABLE IF EXISTS {self.table}")
            self._create()

    def close(self) -> None:
        self.conn.close()


# ------------------------------------------------------- pgvector as the index
class PgVectorIndex:
    """Same interface as index.LocalIndex, but the HNSW index lives in PostgreSQL.

    Bulk loads are fastest when the HNSW index is built after the data is in
    (pgvector's own advice), so `finalize()` builds it; later inserts update it
    incrementally, which is how streaming data behaves.
    """

    backend = "pgvector"

    def __init__(self, dsn: str, shard_id: int, dim: int, M: int = 16,
                 ef_construction: int = 200, ef_search: int = 64, reset: bool = True,
                 build_workers: int = 2, maintenance_mem: str = "1GB") -> None:
        ensure_database(dsn)
        self.dsn, self.dim = dsn, dim
        self.M, self.efc, self.default_ef = M, ef_construction, ef_search
        self.build_workers, self.maintenance_mem = build_workers, maintenance_mem
        self.table = f"shard_{shard_id}_vectors"
        self.index_name = f"shard_{shard_id}_hnsw"
        self._local = threading.local()          # one connection per gRPC worker thread
        self._all: list = []
        self._all_lock = threading.Lock()
        conn = self._conn()
        if reset:
            conn.execute(f"DROP TABLE IF EXISTS {self.table}")
        conn.execute(f"CREATE TABLE IF NOT EXISTS {self.table} "
                     f"(id bigint PRIMARY KEY, embedding vector({dim}) NOT NULL)")
        self._count = conn.execute(f"SELECT count(*) FROM {self.table}").fetchone()[0]
        self.indexed = conn.execute("SELECT 1 FROM pg_indexes WHERE indexname = %s",
                                    (self.index_name,)).fetchone() is not None
        self._write_lock = threading.Lock()
        self.last_build_ms = 0.0

    def _conn(self):
        c = getattr(self._local, "conn", None)
        if c is None or c.closed:
            c, ok = _connect(self.dsn, want_vector=True)
            if not ok:
                raise RuntimeError("the pgvector extension is not installed in this PostgreSQL "
                                   "(run: python scripts/pg.py status)")
            c.execute("SET hnsw.ef_search = %s" % int(self.default_ef))
            # Always answer through the HNSW index. On small shards the planner would
            # otherwise pick an exact table scan, and ef_search would stop mattering.
            c.execute("SET enable_seqscan = off")
            self._local.conn = c
            self._local.ef = self.default_ef
            with self._all_lock:
                self._all.append(c)
        return c

    def __len__(self) -> int:
        return self._count

    def add(self, vectors: np.ndarray, ids: np.ndarray) -> float:
        from .index import normalize
        vectors = normalize(vectors)
        conn = self._conn()
        t0 = time.perf_counter()
        with self._write_lock, conn.cursor() as cur:
            with cur.copy(f"COPY {self.table} (id, embedding) FROM STDIN WITH (FORMAT BINARY)") as copy:
                copy.set_types(["int8", "vector"])
                for i, v in zip(np.asarray(ids).tolist(), vectors):
                    copy.write_row((i, v))
        self._count += len(ids)
        return (time.perf_counter() - t0) * 1000.0

    def finalize(self) -> float:
        """Build the HNSW index if it is not there yet. Returns build milliseconds."""
        if self.indexed or self._count == 0:
            return 0.0
        conn = self._conn()
        t0 = time.perf_counter()
        with self._write_lock:
            conn.execute(f"SET maintenance_work_mem = '{self.maintenance_mem}'")
            conn.execute(f"SET max_parallel_maintenance_workers = {int(self.build_workers)}")
            conn.execute(f"CREATE INDEX {self.index_name} ON {self.table} USING hnsw "
                         f"(embedding vector_ip_ops) WITH (m = {int(self.M)}, "
                         f"ef_construction = {int(self.efc)})")
            conn.execute(f"ANALYZE {self.table}")
        self.indexed = True
        self.last_build_ms = (time.perf_counter() - t0) * 1000.0
        return self.last_build_ms

    def search(self, query: np.ndarray, k: int, ef_search: int | None = None):
        from .index import normalize
        q = normalize(query.reshape(1, -1))[0]
        conn = self._conn()
        ef = max(int(ef_search or self.default_ef), k)
        if self._local.ef != ef:
            conn.execute("SET hnsw.ef_search = %s" % ef)
            self._local.ef = ef
        t0 = time.perf_counter()
        rows = conn.execute(f"SELECT id, (embedding <#> %s) * -1 FROM {self.table} "
                            f"ORDER BY embedding <#> %s LIMIT %s", (q, q, k)).fetchall()
        ms = (time.perf_counter() - t0) * 1000.0
        ids = np.array([r[0] for r in rows], dtype=np.int64)
        scores = np.array([r[1] for r in rows], dtype=np.float32)
        return ids, scores, ms

    def explain(self, query: np.ndarray, k: int = 10) -> str:
        """Query plan, to prove the HNSW index (not a full scan) answers queries."""
        from .index import normalize
        q = normalize(query.reshape(1, -1))[0]
        rows = self._conn().execute(f"EXPLAIN SELECT id FROM {self.table} "
                                    f"ORDER BY embedding <#> %s LIMIT %s", (q, k)).fetchall()
        return "\n".join(r[0] for r in rows)

    def close(self) -> None:
        with self._all_lock:
            for c in self._all:
                try:
                    c.close()
                except Exception:
                    pass
            self._all.clear()
