"""Local vector index used inside each shard.

Three interchangeable backends behind one small interface:
  - "faiss"   : FAISS IndexHNSWFlat (default; prebuilt wheels on Windows/macOS/Linux)
  - "hnswlib" : hnswlib HNSW (needs a C++ compiler on Windows if no wheel exists)
  - "flat"    : exact NumPy search (no extra packages; used for tests and ground truth)

All vectors are L2-normalised, so inner product = cosine similarity and
higher score = closer.
"""
from __future__ import annotations

import threading
import time

import numpy as np


class RWLock:
    """Many concurrent readers (searches) or one writer (insert).

    Neither FAISS nor hnswlib allow adding while searching, so every shard
    guards its index with this lock.

    Writers have priority: once an insert is waiting, new searches queue behind
    it. Without that, a steady stream of overlapping searches would keep the
    reader count above zero for ever and the insert would never run.
    """

    def __init__(self) -> None:
        self._cond = threading.Condition(threading.Lock())
        self._readers = 0
        self._writer = False
        self._writers_waiting = 0

    def acquire_read(self) -> None:
        with self._cond:
            while self._writer or self._writers_waiting:
                self._cond.wait()
            self._readers += 1

    def release_read(self) -> None:
        with self._cond:
            self._readers -= 1
            if self._readers == 0:
                self._cond.notify_all()

    def acquire_write(self) -> None:
        with self._cond:
            self._writers_waiting += 1
            try:
                while self._writer or self._readers:
                    self._cond.wait()
            finally:
                self._writers_waiting -= 1
            self._writer = True

    def release_write(self) -> None:
        with self._cond:
            self._writer = False
            self._cond.notify_all()


def normalize(x: np.ndarray) -> np.ndarray:
    x = np.ascontiguousarray(x, dtype=np.float32)
    norms = np.linalg.norm(x, axis=-1, keepdims=True)
    norms[norms == 0] = 1.0
    return x / norms


class LocalIndex:
    def __init__(self, dim: int, backend: str = "faiss", M: int = 16,
                 ef_construction: int = 200, ef_search: int = 64,
                 initial_capacity: int = 100_000, threads: int = 1) -> None:
        self.dim = dim
        self.backend = backend
        self.M = M
        self.ef_construction = ef_construction
        self.default_ef = ef_search
        self.lock = RWLock()
        self._ef_lock = threading.Lock()   # hnswlib only: its ef setting is index-wide
        self._count = 0

        if backend == "faiss":
            import faiss
            self._faiss = faiss
            faiss.omp_set_num_threads(threads)  # one core per shard, no oversubscription
            hnsw = faiss.IndexHNSWFlat(dim, M, faiss.METRIC_INNER_PRODUCT)
            hnsw.hnsw.efConstruction = ef_construction
            hnsw.hnsw.efSearch = ef_search
            self._hnsw = hnsw
            self._index = faiss.IndexIDMap2(hnsw)
        elif backend == "hnswlib":
            import hnswlib
            self._index = hnswlib.Index(space="ip", dim=dim)
            self._index.init_index(max_elements=initial_capacity, M=M,
                                   ef_construction=ef_construction)
            self._index.set_ef(ef_search)
            self._index.set_num_threads(threads)
        elif backend == "flat":
            self._vecs = np.zeros((0, dim), dtype=np.float32)
            self._ids = np.zeros((0,), dtype=np.int64)
        else:
            raise ValueError(f"unknown backend {backend!r}")

    def __len__(self) -> int:
        return self._count

    def add(self, vectors: np.ndarray, ids: np.ndarray) -> float:
        """Add vectors; returns milliseconds spent inside the index."""
        vectors = normalize(vectors)
        ids = np.ascontiguousarray(ids, dtype=np.int64)
        self.lock.acquire_write()
        try:
            t0 = time.perf_counter()
            if self.backend == "faiss":
                self._index.add_with_ids(vectors, ids)
            elif self.backend == "hnswlib":
                need = self._count + len(ids)
                cap = self._index.get_max_elements()
                if need > cap:
                    self._index.resize_index(max(need, cap * 2))
                self._index.add_items(vectors, ids)
            else:
                self._vecs = np.vstack([self._vecs, vectors])
                self._ids = np.concatenate([self._ids, ids])
            self._count += len(ids)
            return (time.perf_counter() - t0) * 1000.0
        finally:
            self.lock.release_write()

    def search(self, query: np.ndarray, k: int, ef_search: int | None = None):
        """Return (ids, scores, ms) for one query vector."""
        q = normalize(query.reshape(1, -1))
        ef = ef_search or self.default_ef
        self.lock.acquire_read()
        try:
            t0 = time.perf_counter()
            if self._count == 0:
                return np.empty(0, np.int64), np.empty(0, np.float32), 0.0
            kk = min(k, self._count)
            if self.backend == "faiss":
                # efSearch travels with this call, so searches running at the same
                # time with different values cannot change each other's setting.
                params = self._faiss.SearchParametersHNSW(efSearch=max(ef, kk))
                scores, ids = self._index.search(q, kk, params=params)
                ids, scores = ids[0], scores[0]
            elif self.backend == "hnswlib":
                # hnswlib's ef is index-wide (no per-call option), so a search that
                # needs a different value changes it and searches under a small lock.
                with self._ef_lock:
                    if self._index.ef != max(ef, kk):
                        self._index.set_ef(max(ef, kk))
                    labels, dists = self._index.knn_query(q, k=kk)
                ids, scores = labels[0].astype(np.int64), (1.0 - dists[0]).astype(np.float32)
            else:
                sims = self._vecs @ q[0]
                top = np.argpartition(-sims, kk - 1)[:kk]
                top = top[np.argsort(-sims[top])]
                ids, scores = self._ids[top], sims[top]
            keep = ids >= 0
            return ids[keep], scores[keep].astype(np.float32), (time.perf_counter() - t0) * 1000.0
        finally:
            self.lock.release_read()

    def all_vectors(self):
        """Only for the flat backend (used to rebuild state in tests)."""
        return self._vecs, self._ids
