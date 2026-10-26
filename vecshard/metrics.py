"""Metric definitions, one place, used by every script."""
from __future__ import annotations

import numpy as np


def exact_topk(corpus: np.ndarray, queries: np.ndarray, k: int, ids: np.ndarray | None = None,
               chunk: int = 256) -> np.ndarray:
    """True top-k neighbour ids by brute force (ground truth for recall).

    Uses FAISS IndexFlatIP when installed (fast), otherwise NumPy.
    """
    ids = np.arange(len(corpus), dtype=np.int64) if ids is None else ids
    try:
        import faiss
        index = faiss.IndexFlatIP(corpus.shape[1])
        index.add(np.ascontiguousarray(corpus, np.float32))
        _, pos = index.search(np.ascontiguousarray(queries, np.float32), k)
        return ids[pos]
    except ImportError:
        out = np.empty((len(queries), k), dtype=np.int64)
        for i in range(0, len(queries), chunk):
            sims = queries[i:i + chunk] @ corpus.T
            top = np.argpartition(-sims, k - 1, axis=1)[:, :k]
            order = np.argsort(-np.take_along_axis(sims, top, axis=1), axis=1)
            out[i:i + chunk] = ids[np.take_along_axis(top, order, axis=1)]
        return out


def recall_at_k(found: np.ndarray, truth: np.ndarray) -> float:
    """Share of the true top-k neighbours that were returned."""
    k = len(truth)
    return len(np.intersect1d(found[:k], truth)) / k if k else 1.0


def latency_summary(ms: np.ndarray, prefix: str = "") -> dict:
    ms = np.asarray(ms, dtype=float)
    if len(ms) == 0:
        return {}
    return {
        f"{prefix}p50_ms": float(np.percentile(ms, 50)),
        f"{prefix}p95_ms": float(np.percentile(ms, 95)),
        f"{prefix}p99_ms": float(np.percentile(ms, 99)),
        f"{prefix}mean_ms": float(ms.mean()),
    }


def coeff_of_variation(x) -> float:
    """Std / mean. 0 = perfectly balanced shards; higher = lopsided."""
    x = np.asarray(x, dtype=float)
    return float(x.std() / x.mean()) if x.mean() > 0 else 0.0
