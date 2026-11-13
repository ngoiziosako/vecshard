"""One storage node: an HNSW index plus optional PostgreSQL.

backend = faiss | hnswlib | flat : in-memory HNSW answers queries; PostgreSQL
                                   (if a DSN is given) is the durable copy.
backend = pgvector               : PostgreSQL + pgvector is the index; every
                                   query is SQL against its HNSW index.

Run as its own process (one per shard) to simulate a multi-node cluster:

    python -m vecshard.shard --shard-id 0 --port 50051 --dim 384
"""
from __future__ import annotations

import argparse
import logging
import os
import threading
import time
from concurrent import futures

import numpy as np

from .index import LocalIndex

log = logging.getLogger("vecshard.shard")


class ShardCore:
    """Everything a shard does, independent of how it is called (gRPC or in-process)."""

    def __init__(self, shard_id: int, dim: int, backend: str = "faiss", M: int = 16,
                 ef_construction: int = 200, ef_search: int = 64,
                 pg_dsn: str | None = None, reset: bool = True) -> None:
        self.shard_id = shard_id
        self.dim = dim
        self.backend = backend
        self.pg_dsn = pg_dsn
        self._index_args = dict(backend=backend, M=M, ef_construction=ef_construction,
                                ef_search=ef_search)
        self.store = None
        if backend == "pgvector":
            if not pg_dsn:
                raise ValueError("backend 'pgvector' needs a PostgreSQL DSN (--pg-dsn)")
            from .storage import PgVectorIndex
            self.index = PgVectorIndex(pg_dsn, shard_id, dim, M=M, ef_construction=ef_construction,
                                       ef_search=ef_search, reset=reset)
            if not reset:
                log.info("shard %d reopened %d vectors in PostgreSQL", shard_id, len(self.index))
            return
        self.index = LocalIndex(dim, **self._index_args)
        if pg_dsn:
            from .storage import PgStore
            self.store = PgStore(pg_dsn, shard_id, dim)
            if reset:
                self.store.truncate()
            else:
                t0 = time.perf_counter()
                for vecs, ids in self.store.load_all():  # recover after a restart
                    self.index.add(vecs, ids)
                log.info("shard %d recovered %d vectors from PostgreSQL in %.1fs", shard_id,
                         len(self.index), time.perf_counter() - t0)

    @property
    def storage(self) -> str:
        """Where this shard keeps its vectors, as written to the "storage" CSV column."""
        if self.backend == "pgvector":
            return "postgres-pgvector-index"
        if self.store is not None:
            return f"postgres-{self.store.kind}"
        return "memory"

    def search(self, query: np.ndarray, k: int, ef_search: int | None = None):
        """Local top-k on this shard only: (ids, scores, search_ms)."""
        return self.index.search(query, k, ef_search)

    def insert(self, vectors: np.ndarray, ids: np.ndarray, durable: bool = True):
        """Add vectors to the index (and to PostgreSQL if durable): (count, index_ms, store_ms).

        The two times are kept apart so storage cost never hides indexing cost."""
        index_ms = self.index.add(vectors, ids)
        if self.backend == "pgvector":
            return len(ids), index_ms, 0.0   # the index is the durable store
        store_ms = 0.0
        if durable and self.store is not None:
            store_ms = self.store.write(vectors, ids)
        return len(ids), index_ms, store_ms

    def count(self) -> int:
        return len(self.index)

    def finalize(self) -> float:
        """Called after a bulk load. Builds pgvector's HNSW index; no-op otherwise."""
        fin = getattr(self.index, "finalize", None)
        return fin() if fin else 0.0

    def reset(self) -> None:
        """Drop all vectors (used between benchmark runs on long-lived shards)."""
        if self.backend == "pgvector":
            self.index.close()
            from .storage import PgVectorIndex
            a = self._index_args
            self.index = PgVectorIndex(self.pg_dsn, self.shard_id, self.dim, M=a["M"],
                                       ef_construction=a["ef_construction"],
                                       ef_search=a["ef_search"], reset=True)
            return
        self.index = LocalIndex(self.dim, **self._index_args)
        if self.store is not None:
            self.store.truncate()


def serve(args: argparse.Namespace) -> None:
    """Run one shard as a gRPC server until the process is stopped.

    Each shard is its own OS process with its own port, reached only over gRPC,
    so every query really crosses a network stack and the byte counts are real
    protobuf sizes. On one machine the shards still share the CPU cores and the
    PostgreSQL server. `--delay-ms` / `--jitter-ms` add an
    artificial wait to every search, to imitate a slower network than loopback."""
    import grpc

    from . import rpc

    pb2, pb2_grpc = rpc.load()
    core = ShardCore(args.shard_id, args.dim, backend=args.backend, M=args.M,
                     ef_construction=args.ef_construction, ef_search=args.ef_search,
                     pg_dsn=args.pg_dsn or None, reset=not args.recover)

    jitter_rng = np.random.default_rng(1000 + args.shard_id)
    jitter_lock = threading.Lock()

    class Servicer(pb2_grpc.ShardServicer):
        def Search(self, request, context):
            # Emulated network round trip: a fixed part (distance, switches) plus a
            # random part (queueing, retransmits). The random part is exponential,
            # so most calls are fast and a few are slow - like a real network.
            wait = args.delay_ms
            if args.jitter_ms > 0:
                with jitter_lock:
                    wait += float(jitter_rng.exponential(args.jitter_ms))
            if wait > 0:
                time.sleep(wait / 1000.0)
            q = np.frombuffer(request.query, dtype=np.float32)
            ids, scores, ms = core.search(q, request.k, request.ef_search or None)
            return pb2.SearchReply(ids=ids.tolist(), scores=scores.tolist(), search_ms=ms)

        def Insert(self, request, context):
            ids = np.asarray(request.ids, dtype=np.int64)
            vecs = np.frombuffer(request.vectors, dtype=np.float32).reshape(len(ids), core.dim)
            n, index_ms, store_ms = core.insert(vecs, ids, durable=request.durable)
            return pb2.InsertReply(count=n, index_ms=index_ms, store_ms=store_ms)

        def Reset(self, request, context):
            core.reset()
            return self.Stats(request, context)

        def Finalize(self, request, context):
            return pb2.FinalizeReply(build_ms=core.finalize())

        def Stats(self, request, context):
            return pb2.StatsReply(shard_id=core.shard_id, count=core.count(), dim=core.dim,
                                  backend=core.backend, has_store=core.storage != "memory",
                                  storage=core.storage, instance=args.instance)

    server = grpc.server(futures.ThreadPoolExecutor(max_workers=args.workers),
                         options=rpc.CHANNEL_OPTIONS)
    pb2_grpc.add_ShardServicer_to_server(Servicer(), server)
    # A port that is already taken (e.g. a shard left over from a crashed run)
    # must end this process, not leave it running without a listening port.
    if not server.add_insecure_port(f"{args.host}:{args.port}"):
        raise SystemExit(f"shard {args.shard_id}: cannot listen on {args.host}:{args.port} "
                         "(port already in use?)")
    server.start()
    log.info("shard %d listening on %s:%d (backend=%s, storage=%s)", args.shard_id,
             args.host, args.port, args.backend, core.storage)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        server.stop(grace=1)


def main() -> None:
    p = argparse.ArgumentParser(description="Run one vecshard storage node")
    p.add_argument("--shard-id", type=int, required=True)
    p.add_argument("--port", type=int, required=True)
    p.add_argument("--host", default=os.environ.get("VECSHARD_HOST", "127.0.0.1"),
                   help="use 0.0.0.0 inside Docker")
    p.add_argument("--dim", type=int, default=384)
    p.add_argument("--backend", default=os.environ.get("VECSHARD_BACKEND", "faiss"),
                   choices=["faiss", "hnswlib", "flat", "pgvector"])
    p.add_argument("--M", type=int, default=16)
    p.add_argument("--ef-construction", type=int, default=200)
    p.add_argument("--ef-search", type=int, default=64)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--delay-ms", type=float, default=0.0,
                   help="add a fixed delay per search to emulate a real network hop")
    p.add_argument("--jitter-ms", type=float, default=0.0,
                   help="plus a random delay per search (exponential, this mean)")
    p.add_argument("--pg-dsn", default=os.environ.get("VECSHARD_PG_DSN", ""),
                   help="PostgreSQL DSN; leave empty to run without durable storage")
    p.add_argument("--recover", action="store_true",
                   help="rebuild the index from PostgreSQL instead of starting empty")
    p.add_argument("--instance", default="",
                   help="token reported back in Stats; set by LocalCluster to recognise its own shards")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    serve(p.parse_args())


if __name__ == "__main__":
    main()
