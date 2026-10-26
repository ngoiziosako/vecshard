"""Pick sensible margins for adaptive probing, on queries the benchmark never uses.

    python scripts/calibrate_adaptive.py --size 100000 --nodes 4 8

For each held-out query (queries 1000-1499; the benchmark uses 0-999):
  kth  = 10th best score found on the nearest shard
  next = similarity of the query to the 2nd shard's nearest cluster centre
  gap  = kth - next
Adaptive probing asks the 2nd shard when next + margin >= kth, i.e. gap <= margin.
So the quantiles of "gap" say which margin gives which share of 2-round queries.
Exact search (NumPy) is used, so no index error mixes in.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vecshard.data import DATA_DIR  # noqa: E402
from vecshard.index import normalize  # noqa: E402
from vecshard.routers import make_router  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="msmarco")
    ap.add_argument("--size", type=int, default=100000)
    ap.add_argument("--nodes", type=int, nargs="+", default=[4, 8])
    a = ap.parse_args()
    corpus = normalize(np.asarray(np.load(DATA_DIR / f"{a.dataset}_corpus.npy", mmap_mode="r")[: a.size],
                                  dtype=np.float32))
    queries = normalize(np.load(DATA_DIR / f"{a.dataset}_queries.npy")[1000:1500].astype(np.float32))
    for n in a.nodes:
        r = make_router("cluster", n, corpus)
        owner = r.assign(corpus, np.arange(len(corpus)))
        gaps, missed = [], []
        exact = np.argpartition(-(queries @ corpus.T), 9, axis=1)[:, :10]
        for qi, q in enumerate(queries):
            shards, best = r.ranked_shards(q)
            sel = np.nonzero(owner == shards[0])[0]
            s = corpus[sel] @ q
            kth = np.sort(s)[-10]
            gaps.append(kth - best[1])
            missed.append(float(np.mean(owner[exact[qi]] != shards[0])))  # share of true top-10 not on shard 1
        gaps, missed = np.array(gaps), np.array(missed)
        print(f"N={n}: gap quantiles (10/25/50/75/90%):",
              " ".join(f"{x:.3f}" for x in np.quantile(gaps, [.1, .25, .5, .75, .9])))
        print(f"   queries that lose answers by asking only shard 1: {np.mean(missed > 0):.0%}")
        lo, hi = gaps[missed > 0], gaps[missed == 0]
        print(f"   median gap when answers are missing: {np.median(lo):.3f}; when not: {np.median(hi):.3f}")
        for m in (-0.1, -0.05, 0.0, 0.05, 0.1, 0.15, 0.2):
            ask = gaps <= m
            caught = np.mean(ask[missed > 0]) if (missed > 0).any() else float("nan")
            print(f"   margin {m:+.2f}: 2nd round for {ask.mean():5.0%} of queries; "
                  f"catches {caught:5.0%} of the queries that need it")


if __name__ == "__main__":
    main()
