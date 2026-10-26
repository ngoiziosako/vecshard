"""Phase 1 baseline: one machine, one HNSW index, no sharding.

    python scripts/phase1_baseline.py --size 100000

Builds an exact index (the answer key) and an HNSW index on the same vectors,
then reports recall@10 and per-query latency for HNSW. These are the numbers
every sharded run is compared against.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import faiss
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vecshard.data import DATA_DIR  # noqa: E402
from vecshard.index import normalize  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="msmarco")
    ap.add_argument("--size", type=int, default=100000)
    ap.add_argument("--queries", type=int, default=1000)
    ap.add_argument("--k", type=int, default=10)
    a = ap.parse_args()

    corpus = normalize(np.asarray(np.load(DATA_DIR / f"{a.dataset}_corpus.npy", mmap_mode="r")[: a.size],
                                  dtype=np.float32))
    queries = normalize(np.load(DATA_DIR / f"{a.dataset}_queries.npy")[: a.queries].astype(np.float32))
    dim = corpus.shape[1]
    print(f"{len(corpus):,} vectors, {len(queries):,} queries, {dim} dimensions")

    truth = faiss.IndexFlatIP(dim)               # exact: compares every vector
    truth.add(corpus)
    _, gt = truth.search(queries, a.k)

    hnsw = faiss.IndexHNSWFlat(dim, 16, faiss.METRIC_INNER_PRODUCT)
    hnsw.hnsw.efConstruction = 200
    t0 = time.perf_counter()
    hnsw.add(corpus)
    print(f"HNSW build: {time.perf_counter() - t0:.1f} s")
    hnsw.hnsw.efSearch = 64

    lat, rec = [], []
    for i, q in enumerate(queries):
        t0 = time.perf_counter()
        _, found = hnsw.search(q[None, :], a.k)
        lat.append((time.perf_counter() - t0) * 1000)
        rec.append(len(set(found[0]) & set(gt[i])) / a.k)
    lat = np.array(lat)
    print(f"recall@{a.k}: {np.mean(rec):.3f}")
    print(f"latency p50: {np.percentile(lat, 50):.3f} ms   p99: {np.percentile(lat, 99):.3f} ms")
    print(f"single-thread QPS: {1000 / lat.mean():.0f}")


if __name__ == "__main__":
    main()
