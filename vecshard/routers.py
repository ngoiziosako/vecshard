"""Partitioning strategies: where a vector lives, and which shards a query asks.

HashRouter     - placement ignores meaning; every query asks all N shards.
ClusterRouter  - k-means groups similar vectors; a query asks only the p shards
                 whose clusters are nearest to it.

ClusterRouter over-partitions: it trains k = over_factor * N small clusters and
packs them onto N shards so each shard holds about the same number of vectors.
Moving or balancing small units is how production databases rebalance too.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

import numpy as np

from .index import normalize

_MASK64 = (1 << 64) - 1


def splitmix64(x: np.ndarray) -> np.ndarray:
    """Well-mixed 64-bit hash, so consecutive ids spread evenly across shards."""
    z = (x.astype(np.uint64) + np.uint64(0x9E3779B97F4A7C15)) & np.uint64(_MASK64)
    z = (z ^ (z >> np.uint64(30))) * np.uint64(0xBF58476D1CE4E5B9)
    z = (z ^ (z >> np.uint64(27))) * np.uint64(0x94D049BB133111EB)
    return z ^ (z >> np.uint64(31))


class HashRouter:
    name = "hash"

    def __init__(self, n_shards: int) -> None:
        self.n_shards = n_shards

    def assign(self, vectors: np.ndarray, ids: np.ndarray) -> np.ndarray:
        with np.errstate(over="ignore"):
            return (splitmix64(np.asarray(ids)) % np.uint64(self.n_shards)).astype(np.int64)

    def route(self, query: np.ndarray, p: int | None = None) -> list[int]:
        return list(range(self.n_shards))  # placement ignores meaning: ask everyone

    def describe(self) -> dict:
        return {"strategy": "hash", "n_shards": self.n_shards}


@dataclass
class ClusterRouter:
    n_shards: int
    over_factor: int = 8
    seed: int = 42
    name: str = "cluster"
    centroids: np.ndarray | None = None
    cluster_to_shard: np.ndarray | None = None
    cluster_sizes: np.ndarray | None = field(default=None, repr=False)
    # Boundary replication: the share of vectors (those closest to a border
    # between two shards) that are ALSO stored on their second-nearest shard.
    # 0 = off. The cut-off is learned once at fit time and kept as replicate_gap.
    replicate_frac: float = 0.0
    replicate_gap: float = -1.0

    def fit(self, train: np.ndarray, sample_size: int = 100_000) -> "ClusterRouter":
        """Train centroids on a sample, then pack clusters onto shards."""
        from sklearn.cluster import MiniBatchKMeans

        rng = np.random.default_rng(self.seed)
        x = normalize(train)
        if len(x) > sample_size:
            x = x[rng.choice(len(x), sample_size, replace=False)]
        k = min(self.over_factor * self.n_shards, len(x))
        km = MiniBatchKMeans(n_clusters=k, random_state=self.seed, batch_size=4096,
                             n_init=3, max_iter=100)
        km.fit(x)
        self.centroids = normalize(km.cluster_centers_)
        # Size each cluster on the full training set, then balance.
        sizes = np.bincount(self._nearest_cluster(normalize(train)), minlength=k)
        self.cluster_sizes = sizes
        self.cluster_to_shard = self._pack(sizes)
        if self.replicate_frac > 0:
            _, _, gap = self._two_shards(normalize(train))
            self.replicate_gap = float(np.quantile(gap, self.replicate_frac))
        return self

    def _shard_sims(self, x: np.ndarray, chunk: int = 50_000) -> np.ndarray:
        """(n, N): each vector's similarity to the nearest cluster centre on each shard."""
        out = np.empty((len(x), self.n_shards), dtype=np.float32)
        for i in range(0, len(x), chunk):
            sims = x[i:i + chunk] @ self.centroids.T
            for s in range(self.n_shards):
                out[i:i + chunk, s] = sims[:, self.cluster_to_shard == s].max(axis=1)
        return out

    def _two_shards(self, x: np.ndarray):
        """Nearest shard, second-nearest shard, and the similarity gap between them.
        A small gap = the vector sits near the border between two shards."""
        ss = self._shard_sims(x)
        top2 = np.argsort(-ss, axis=1)[:, :2]
        rows = np.arange(len(x))
        gap = ss[rows, top2[:, 0]] - ss[rows, top2[:, 1]]
        return top2[:, 0].astype(np.int64), top2[:, 1].astype(np.int64), gap

    def placements(self, vectors: np.ndarray, ids: np.ndarray):
        """Every (row, shard) copy to store. Without replication: one copy per
        vector, on its nearest shard. With replication: border vectors (gap at or
        below the learned cut-off) get a second copy on the second-nearest shard."""
        x = normalize(vectors)
        if self.replicate_frac <= 0 or self.n_shards < 2:
            return np.arange(len(x)), self.assign(vectors, ids)
        first, second, gap = self._two_shards(x)
        # Primary copy follows the nearest cluster, exactly as without replication.
        primary = self.cluster_to_shard[self._nearest_cluster(x)]
        extra = np.nonzero(gap <= self.replicate_gap)[0]
        extra_shard = np.where(first[extra] == primary[extra], second[extra], first[extra])
        rows = np.concatenate([np.arange(len(x)), extra])
        shards = np.concatenate([primary, extra_shard]).astype(np.int64)
        return rows, shards

    def _pack(self, sizes: np.ndarray) -> np.ndarray:
        """Greedy bin packing: biggest cluster first, onto the emptiest shard.

        An empty cluster adds no load, so it goes to the shard holding the
        fewest clusters instead. Otherwise every empty cluster would land on
        the same shard and could leave another shard with no cluster at all
        (it would then never receive a vector or a query)."""
        load = np.zeros(self.n_shards, dtype=np.int64)
        held = np.zeros(self.n_shards, dtype=np.int64)
        mapping = np.zeros(len(sizes), dtype=np.int64)
        for c in np.argsort(-sizes):
            s = int(np.argmin(load)) if sizes[c] > 0 else int(np.argmin(held))
            mapping[c] = s
            load[s] += sizes[c]
            held[s] += 1
        return mapping

    def _nearest_cluster(self, x: np.ndarray, chunk: int = 50_000) -> np.ndarray:
        out = np.empty(len(x), dtype=np.int64)
        for i in range(0, len(x), chunk):
            out[i:i + chunk] = np.argmax(x[i:i + chunk] @ self.centroids.T, axis=1)
        return out

    def assign(self, vectors: np.ndarray, ids: np.ndarray) -> np.ndarray:
        return self.cluster_to_shard[self._nearest_cluster(normalize(vectors))]

    def route(self, query: np.ndarray, p: int = 1) -> list[int]:
        """Walk clusters from nearest to farthest until p distinct shards are found."""
        sims = self.centroids @ normalize(query.reshape(1, -1))[0]
        shards: list[int] = []
        for c in np.argsort(-sims):
            s = int(self.cluster_to_shard[c])
            if s not in shards:
                shards.append(s)
                if len(shards) == p:
                    break
        return shards

    def ranked_shards(self, query: np.ndarray) -> tuple[list[int], list[float]]:
        """All shards, nearest first, with each shard's best centroid similarity.

        Used by adaptive probing: the similarity is a cheap estimate of how good
        the best answers on that shard could be, before asking it."""
        sims = self.centroids @ normalize(query.reshape(1, -1))[0]
        shards: list[int] = []
        best: list[float] = []
        for c in np.argsort(-sims):
            s = int(self.cluster_to_shard[c])
            if s not in shards:
                shards.append(s)
                best.append(float(sims[c]))
                if len(shards) == self.n_shards:
                    break
        return shards, best

    def extend(self, recent: np.ndarray, all_vectors: np.ndarray) -> "ClusterRouter":
        """Incremental re-clustering: learn NEW clusters from recently arrived data
        only, keep every old cluster where it is, and place each new cluster on
        the shard with the least data. Old data mostly stays put."""
        from sklearn.cluster import MiniBatchKMeans

        k_old = len(self.centroids)
        k_new = max(self.n_shards, int(round(k_old * len(recent) / max(1, len(all_vectors)))))
        x = normalize(recent)
        km = MiniBatchKMeans(n_clusters=min(k_new, len(x)), random_state=self.seed,
                             batch_size=4096, n_init=3, max_iter=100).fit(x)
        new_c = normalize(km.cluster_centers_)
        self.centroids = np.vstack([self.centroids, new_c]).astype(np.float32)
        sizes = np.bincount(self._nearest_cluster(normalize(all_vectors)),
                            minlength=len(self.centroids))
        # Current shard loads come from the old clusters' new sizes.
        load = np.zeros(self.n_shards, dtype=np.int64)
        for c in range(k_old):
            load[self.cluster_to_shard[c]] += sizes[c]
        mapping = np.concatenate([self.cluster_to_shard,
                                  np.zeros(len(new_c), dtype=np.int64)])
        for c in k_old + np.argsort(-sizes[k_old:]):
            s = int(np.argmin(load))
            mapping[c] = s
            load[s] += sizes[c]
        self.cluster_to_shard = mapping
        self.cluster_sizes = sizes
        return self

    def describe(self) -> dict:
        return {"strategy": "cluster", "n_shards": self.n_shards,
                "n_clusters": int(len(self.centroids)), "over_factor": self.over_factor,
                "replicate_frac": self.replicate_frac, "replicate_gap": self.replicate_gap}

    def save(self, path: str) -> None:
        np.savez(path, centroids=self.centroids, cluster_to_shard=self.cluster_to_shard,
                 meta=json.dumps(self.describe()))

    @classmethod
    def load(cls, path: str) -> "ClusterRouter":
        z = np.load(path)
        meta = json.loads(str(z["meta"]))
        r = cls(n_shards=meta["n_shards"], over_factor=meta["over_factor"],
                replicate_frac=meta.get("replicate_frac", 0.0),
                replicate_gap=meta.get("replicate_gap", -1.0))
        r.centroids, r.cluster_to_shard = z["centroids"], z["cluster_to_shard"]
        return r


def make_router(strategy: str, n_shards: int, train: np.ndarray | None = None,
                over_factor: int = 8, seed: int = 42, replicate_frac: float = 0.0,
                train_sample: int = 100_000):
    if strategy == "hash":
        return HashRouter(n_shards)
    if strategy == "cluster":
        if train is None:
            raise ValueError("cluster strategy needs training vectors")
        return ClusterRouter(n_shards, over_factor=over_factor, seed=seed,
                             replicate_frac=replicate_frac).fit(train, sample_size=train_sample)
    raise ValueError(f"unknown strategy {strategy!r}")
