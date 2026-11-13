"""Two ways for the coordinator to talk to a shard, with the same interface.

GrpcShardClient  - a real network call to a shard process (the experiment).
LocalShardClient - an in-process call (fast development and unit tests).

Both report bytes sent and received, so cross-node traffic is measured as a
count, which stays meaningful even when all "nodes" share one laptop.
"""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np


@dataclass
class SearchResult:
    shard: int
    ids: np.ndarray
    scores: np.ndarray
    search_ms: float      # time inside the shard's index
    rpc_ms: float         # from sending this shard's request to ITS reply arriving
                          # (network + queueing on that shard; not waiting on other shards)
    bytes_sent: int
    bytes_recv: int


_local_pool: ThreadPoolExecutor | None = None
_local_pool_lock = threading.Lock()


def _pool() -> ThreadPoolExecutor:
    """One shared thread pool for in-process shard calls, created on first use."""
    global _local_pool
    with _local_pool_lock:
        if _local_pool is None:
            _local_pool = ThreadPoolExecutor(max_workers=32, thread_name_prefix="local-shard")
        return _local_pool


class LocalShardClient:
    def __init__(self, shard_id: int, core) -> None:
        self.shard_id = shard_id
        self.core = core

    def _search(self, query: np.ndarray, k: int, ef: int, t0: float) -> SearchResult:
        ids, scores, ms = self.core.search(query, k, ef)
        return SearchResult(self.shard_id, ids, scores, ms, (time.perf_counter() - t0) * 1000.0,
                            bytes_sent=query.nbytes + 8, bytes_recv=ids.nbytes + scores.nbytes + 4)

    def search_async(self, query: np.ndarray, k: int, ef: int):
        """Start the search on a worker thread and return a future, so a fan-out
        asks its shards at the same time - as the gRPC client does."""
        return _pool().submit(self._search, query, k, ef, time.perf_counter())

    def insert(self, vectors: np.ndarray, ids: np.ndarray, durable: bool = True):
        return self.core.insert(vectors, ids, durable)

    def count(self) -> int:
        return self.core.count()

    def reset(self) -> None:
        self.core.reset()

    def finalize(self) -> float:
        return self.core.finalize()

    def storage(self) -> str:
        return self.core.storage

    def close(self) -> None:
        pass


class _Done:
    """A completed future: for fake clients that already have their answer."""

    def __init__(self, value) -> None:
        self._value = value

    def result(self):
        return self._value


class GrpcShardClient:
    def __init__(self, shard_id: int, address: str) -> None:
        import grpc

        from . import rpc

        self.pb2, pb2_grpc = rpc.load()
        self.shard_id = shard_id
        self.address = address
        self.channel = grpc.insecure_channel(address, options=rpc.CHANNEL_OPTIONS)
        self.stub = pb2_grpc.ShardStub(self.channel)

    def wait_ready(self, timeout: float = 30.0) -> None:
        import grpc
        grpc.channel_ready_future(self.channel).result(timeout=timeout)

    def search_async(self, query: np.ndarray, k: int, ef: int):
        req = self.pb2.SearchRequest(query=np.ascontiguousarray(query, np.float32).tobytes(),
                                     k=k, ef_search=ef)
        t0 = time.perf_counter()
        fut = self.stub.Search.future(req)
        return _GrpcPending(self.shard_id, fut, t0, req.ByteSize())

    def insert(self, vectors: np.ndarray, ids: np.ndarray, durable: bool = True):
        req = self.pb2.InsertRequest(vectors=np.ascontiguousarray(vectors, np.float32).tobytes(),
                                     ids=np.asarray(ids, np.int64).tolist(), durable=durable)
        rep = self.stub.Insert(req)
        return rep.count, rep.index_ms, rep.store_ms

    def count(self) -> int:
        return self.stub.Stats(self.pb2.StatsRequest()).count

    def instance(self) -> str:
        """The token the shard process was started with ("" if it had none)."""
        return self.stub.Stats(self.pb2.StatsRequest()).instance

    def reset(self) -> None:
        self.stub.Reset(self.pb2.StatsRequest())

    def finalize(self) -> float:
        return self.stub.Finalize(self.pb2.StatsRequest()).build_ms

    def storage(self) -> str:
        return self.stub.Stats(self.pb2.StatsRequest()).storage

    def close(self) -> None:
        self.channel.close()


class _GrpcPending:
    """A search in flight. The reply time is stamped the moment this shard's
    reply arrives (a done-callback), not when the coordinator gets round to
    collecting it - otherwise a fast shard collected after a slow one would be
    charged the slow one's time."""

    def __init__(self, shard_id: int, fut, t0: float, sent: int) -> None:
        self.shard_id, self.fut, self.t0, self.sent = shard_id, fut, t0, sent
        self.t_done: float | None = None
        fut.add_done_callback(self._stamp)

    def _stamp(self, _fut) -> None:
        self.t_done = time.perf_counter()

    def result(self) -> SearchResult:
        rep = self.fut.result()
        # result() can return just before the callback has run: fall back to now.
        t_done = self.t_done if self.t_done is not None else time.perf_counter()
        rpc_ms = (t_done - self.t0) * 1000.0
        return SearchResult(self.shard_id, np.asarray(rep.ids, np.int64),
                            np.asarray(rep.scores, np.float32), rep.search_ms, rpc_ms,
                            bytes_sent=self.sent, bytes_recv=rep.ByteSize())
