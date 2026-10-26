"""Datasets and query workloads.

Real data: run scripts/embed.py once; it writes data/<name>_corpus.npy,
data/<name>_queries.npy and (optionally) data/<name>_drift.npy.

Synthetic data: a topic mixture on the unit sphere. No downloads, good for
smoke tests and for checking that the pipeline behaves before the real runs.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .index import normalize

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


@dataclass
class Dataset:
    name: str
    corpus: np.ndarray            # (n, dim) float32, unit length
    queries: np.ndarray           # (q, dim)
    drift: np.ndarray | None      # vectors from new topics, inserted later
    corpus_topics: np.ndarray | None = None
    query_topics: np.ndarray | None = None

    @property
    def dim(self) -> int:
        return self.corpus.shape[1]


def synthetic(n: int, dim: int = 384, n_topics: int = 50, n_queries: int = 1000,
              n_drift_topics: int = 10, drift_size: int | None = None, seed: int = 42,
              noise: float = 0.07, subtopic_spread: float = 1.0) -> Dataset:
    """Topics with sub-topics, so neighbourhoods are uneven like real text."""
    rng = np.random.default_rng(seed)
    total_topics = n_topics + n_drift_topics
    topics = normalize(rng.standard_normal((total_topics, dim)))
    subs_per_topic = 8
    subs = normalize(np.repeat(topics, subs_per_topic, axis=0)
                     + subtopic_spread * normalize(rng.standard_normal((total_topics * subs_per_topic, dim))))

    def draw(m: int, topic_ids: np.ndarray, weights: np.ndarray | None = None):
        t = rng.choice(topic_ids, size=m, p=weights)
        s = t * subs_per_topic + rng.integers(0, subs_per_topic, size=m)
        x = subs[s] + noise * rng.standard_normal((m, dim)).astype(np.float32)
        return normalize(x), t

    base = np.arange(n_topics)
    # Uneven topic popularity (Zipf-like), as in real corpora.
    w = 1.0 / np.arange(1, n_topics + 1) ** 0.7
    w /= w.sum()
    corpus, ct = draw(n, base, w)
    queries, qt = draw(n_queries, base, w)
    drift_n = drift_size if drift_size is not None else max(n // 4, 1)
    drift, _ = draw(drift_n, np.arange(n_topics, total_topics))
    return Dataset(f"synthetic{n}", corpus, queries, drift, ct, qt)


def load(name: str, size: int | None = None, n_queries: int = 1000) -> Dataset:
    corpus = np.load(DATA_DIR / f"{name}_corpus.npy", mmap_mode="r")
    queries = np.load(DATA_DIR / f"{name}_queries.npy")
    drift_path = DATA_DIR / f"{name}_drift.npy"
    drift = np.load(drift_path) if drift_path.exists() else None
    if size is not None:
        corpus = corpus[:size]
    return Dataset(f"{name}{len(corpus)}", normalize(np.asarray(corpus)),
                   normalize(queries[:n_queries]),
                   normalize(drift) if drift is not None else None)


def query_topics(ds: Dataset, n_topics: int = 20, seed: int = 42) -> np.ndarray:
    """Topic label per query (from the generator, or k-means for real data)."""
    if ds.query_topics is not None:
        return ds.query_topics
    from sklearn.cluster import KMeans
    return KMeans(n_clusters=n_topics, random_state=seed, n_init=3).fit_predict(ds.queries)


def workload(ds: Dataset, kind: str, n: int, seed: int = 42) -> np.ndarray:
    """Indices into ds.queries, in the order they will be sent.

    uniform: every query equally likely.
    skewed : 80% of traffic comes from 20% of topics (a hot spot).
    """
    rng = np.random.default_rng(seed)
    q = len(ds.queries)
    if kind == "uniform":
        return rng.integers(0, q, size=n)
    if kind == "skewed":
        topics = query_topics(ds)
        uniq = np.unique(topics)
        hot = rng.choice(uniq, size=max(1, int(round(0.2 * len(uniq)))), replace=False)
        hot_idx = np.nonzero(np.isin(topics, hot))[0]
        cold_idx = np.nonzero(~np.isin(topics, hot))[0]
        from_hot = rng.random(n) < 0.8
        out = np.where(from_hot, rng.choice(hot_idx, n), rng.choice(cold_idx, n))
        return out
    raise ValueError(f"unknown workload {kind!r}")
