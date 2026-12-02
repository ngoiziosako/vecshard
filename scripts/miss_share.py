"""How often asking only the nearest shard misses part of the answer.

    python scripts/miss_share.py

For each cluster p=1 setting, reads the per-query files results/<exp>/runs/*.csv
(kept out of git, see .gitignore) and reports the share of queries whose top-10
missed at least one true neighbour (recall@10 < 1), next to mean recall@10.
Writes results/miss_share.csv so the figure can be checked without the raw files.

Experiments 3 and 4 used the default efSearch (64); Experiments 8 to 10 swept it.
Set VECSHARD_RESULTS to read and write a different results folder.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import pandas as pd

RESULTS = Path(os.environ.get("VECSHARD_RESULTS", Path(__file__).resolve().parent.parent / "results"))
EXPERIMENTS = ["exp3_eight_shards", "exp4_adaptive_probing", "exp8_fair_comparison",
               "exp9_fair_rerun", "exp10_fair_rerun"]
PATTERN = re.compile(r"^cluster_p1_(?:ef(?P<ef>\d+)_)?n(?P<n>\d+)_size(?P<size>\d+)_uniform_rep\d+$")


def main() -> None:
    rows = []
    for exp in EXPERIMENTS:
        for f in sorted((RESULTS / exp / "runs").glob("cluster_p1_*.csv")):
            m = PATTERN.match(f.stem)
            if not m:            # skips delayed-network and skewed runs
                continue
            d = pd.read_csv(f)
            rows.append({"experiment": exp, "N": int(m["n"]), "size": int(m["size"]),
                         "ef_search": int(m["ef"] or 64), "run": f.stem, "queries": len(d),
                         "miss_share": (d.recall < 1).mean(), "recall_at_10": d.recall.mean()})
    if not rows:
        raise SystemExit(f"no per-query files found under {RESULTS}/*/runs/")
    per_run = pd.DataFrame(rows)
    out = (per_run.groupby(["experiment", "N", "size", "ef_search"], sort=False)
           .agg(runs=("run", "count"), queries=("queries", "first"),
                miss_share=("miss_share", "mean"), miss_min=("miss_share", "min"),
                miss_max=("miss_share", "max"), recall_at_10=("recall_at_10", "mean"))
           .round(3).reset_index())
    out.to_csv(RESULTS / "miss_share.csv", index=False)
    print(out.to_string(index=False))


if __name__ == "__main__":
    main()
