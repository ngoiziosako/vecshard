"""The coordinator: routes each request, fans out to shards, merges top-k.

This is the only component that knows the partitioning strategy. Shards are
identical under both strategies, so any measured difference comes from
placement and routing alone.
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np


@dataclass
class QueryStats:
    """What one query cost: time per stage, and how much it talked to the shards.

    The traffic counts (nodes, messages, bytes) are the cross-node communication
    overhead the project compares between strategies. They are counted, not
    inferred from time, so they stay meaningful even when all shards share one
    machine and talk over loopback."""
    route_ms: float
    fanout_ms: float          # from first request sent to last reply received
    merge_ms: float
    total_ms: float
    nodes_contacted: int
    messages: int             # requests + replies
    bytes_sent: int
    bytes_recv: int
    slowest_shard_ms: float
    max_index_ms: float
    rounds: int = 1           # adaptive probing may ask a second round of shards
    sum_index_ms: float = 0.0  # index time added over every shard asked: the search
                               # work this query caused, whatever the call overhead


class Coordinator:
    """Answers queries and inserts for the whole cluster.

    search(): router picks shards -> ask them in parallel -> merge their top-k.
    insert(): router assigns each vector to a shard (maybe two, with
    replication) -> shards load their parts in parallel."""

    def __init__(self, router, clients: list, k: int = 10, ef_search: int = 64,
                 probe: int = 1, adaptive_margin: float | None = None,
                 max_probe: int | None = None) -> None:
        self.router = router
        self.clients = clients
        self.k = k
        self.ef = ef_search
        self.probe = probe  # p: shards probed per query (cluster strategy only)
        # Adaptive probing (cluster router only): ask the nearest shard first, then
        # ask more only if the answers look weak. None = off.
        self.adaptive_margin = adaptive_margin
        self.max_probe = max_probe

    def _merge(self, results):
        """Combine the shards' answers into one global top-k, best score first."""
        ids = np.concatenate([r.ids for r in results]) if results else np.empty(0, np.int64)
        scores = np.concatenate([r.scores for r in results]) if results else np.empty(0, np.float32)
        if len(results) > 1:
            # With boundary replication the same vector can come back from two
            # shards: keep one copy of each id (its scores are identical).
            uniq, first = np.unique(ids, return_index=True)
            if len(uniq) < len(ids):
                ids, scores = ids[first], scores[first]
        if len(ids) > self.k:
            top = np.argpartition(-scores, self.k - 1)[: self.k]
            top = top[np.argsort(-scores[top])]
        else:
            top = np.argsort(-scores)
        return ids[top], scores[top]

    def _ask(self, query, shards):
        """Send the query to all `shards` at once, then wait for every reply."""
        pending = [self.clients[s].search_async(query, self.k, self.ef) for s in shards]
        return [p.result() for p in pending]

    @staticmethod
    def _stats(t0: float, t1: float, t2: float, t3: float, shards: list, results: list,
               rounds: int = 1) -> QueryStats:
        """QueryStats from the stage timestamps (route t0->t1, fan-out t1->t2,
        merge t2->t3) and the replies of every shard asked."""
        return QueryStats(
            route_ms=(t1 - t0) * 1000.0,
            fanout_ms=(t2 - t1) * 1000.0,
            merge_ms=(t3 - t2) * 1000.0,
            total_ms=(t3 - t0) * 1000.0,
            nodes_contacted=len(shards),
            messages=2 * len(shards),             # one request + one reply per shard
            bytes_sent=sum(r.bytes_sent for r in results),
            bytes_recv=sum(r.bytes_recv for r in results),
            slowest_shard_ms=max((r.rpc_ms for r in results), default=0.0),
            max_index_ms=max((r.search_ms for r in results), default=0.0),
            rounds=rounds,
            sum_index_ms=float(sum(r.search_ms for r in results)),
        )

    # ---------- queries ----------
    def search(self, query: np.ndarray):
        """Find the k nearest stored vectors to `query`.

        Returns (ids, scores, stats, shards): the top-k ids and their similarity
        scores (best first), a QueryStats with the cost of this query, and the
        list of shards asked (nearest first for the cluster router).

        Hash routing asks every shard; cluster routing asks the `probe` nearest;
        with `adaptive_margin` set, the number of shards is decided per query
        (see _search_adaptive)."""
        if self.adaptive_margin is not None:
            return self._search_adaptive(query)
        t0 = time.perf_counter()
        shards = self.router.route(query, self.probe)
        t1 = time.perf_counter()

        results = self._ask(query, shards)
        t2 = time.perf_counter()

        ids, scores = self._merge(results)
        t3 = time.perf_counter()

        return ids, scores, self._stats(t0, t1, t2, t3, shards, results), shards

    def _search_adaptive(self, query: np.ndarray):
        """Round 1: ask only the nearest shard. Look at its k-th best score.
        Round 2: also ask every other shard whose nearest cluster centre is at
        least as similar to the query as that k-th score, minus a margin - i.e.
        shards that could plausibly hold better answers. Bigger margin = asks
        more often = higher recall, more cost."""
        t0 = time.perf_counter()
        ranked, best = self.router.ranked_shards(query)
        limit = min(self.max_probe or len(ranked), len(ranked))
        t1 = time.perf_counter()

        results = self._ask(query, ranked[:1])
        ids, scores = self._merge(results)
        kth = float(scores[-1]) if len(scores) >= self.k else -np.inf
        extra = [ranked[j] for j in range(1, limit) if best[j] + self.adaptive_margin >= kth]
        rounds = 1
        if extra:
            results = results + self._ask(query, extra)
            rounds = 2
        t2 = time.perf_counter()
        ids, scores = self._merge(results)
        t3 = time.perf_counter()
        shards = ranked[:1] + extra
        return ids, scores, self._stats(t0, t1, t2, t3, shards, results, rounds), shards

    # ---------- writes ----------
    def insert(self, vectors: np.ndarray, ids: np.ndarray, durable: bool = True,
               batch: int = 2000) -> dict:
        """Route vectors to shards and insert them, `batch` vectors per call.

        durable=True also writes each vector to the shard's PostgreSQL store (if
        it has one). With a replicating router a vector may go to two shards.
        Returns totals: n vectors, route_ms, index_ms and store_ms (summed over
        shards), wall_ms (end to end) and per_shard (copies sent to each shard)."""
        t0 = time.perf_counter()
        if hasattr(self.router, "placements"):
            rows, owner = self.router.placements(vectors, ids)   # may hold extra copies
        else:
            rows, owner = np.arange(len(ids)), self.router.assign(vectors, ids)
        route_ms = (time.perf_counter() - t0) * 1000.0
        per_shard = np.bincount(owner, minlength=len(self.clients))

        def load(s: int):
            sel = rows[owner == s]
            im = sm = 0.0
            for i in range(0, len(sel), batch):
                part = sel[i:i + batch]
                _, a, b = self.clients[s].insert(vectors[part], ids[part], durable)
                im, sm = im + a, sm + b
            return im, sm

        # Shards load in parallel, like independent nodes would.
        busy = [int(s) for s in np.nonzero(per_shard)[0]]
        with ThreadPoolExecutor(max_workers=max(1, len(busy))) as pool:
            parts = list(pool.map(load, busy))
        index_ms = sum(p[0] for p in parts)
        store_ms = sum(p[1] for p in parts)
        return {"n": int(len(ids)), "route_ms": route_ms, "index_ms": index_ms,
                "store_ms": store_ms, "wall_ms": (time.perf_counter() - t0) * 1000.0,
                "per_shard": per_shard.tolist()}

    def finalize(self) -> list[float]:
        """After a bulk load: let every shard build its index (pgvector). Runs in parallel."""
        with ThreadPoolExecutor(max_workers=len(self.clients)) as pool:
            return list(pool.map(lambda c: c.finalize(), self.clients))

    def shard_sizes(self) -> list[int]:
        """Vectors stored on each shard (replicas included)."""
        return [c.count() for c in self.clients]
