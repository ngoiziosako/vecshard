"""One-page markdown summary of a benchmark run.

    python scripts/summarize.py --out msmarco_faiss_pg

Reads results/<out>/{summary,throughput,build,drift}.csv and writes
results/<out>/SUMMARY.md. Repeats are combined by their median.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent


def fmt_table(df: pd.DataFrame) -> str:
    """A DataFrame as a markdown table.

    Kept separate from tradeoff_analysis.md_table on purpose: this one writes
    missing values as "nan"/"<NA>" instead of empty cells, and changing that
    would change existing SUMMARY.md files."""
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        lines.append("| " + " | ".join(str(r[c]) for c in cols) + " |")
    return "\n".join(lines)


def main() -> None:
    """Write results/<out>/SUMMARY.md: per-size tables, key findings, and load/build times.

    Repeats are combined by their median, which is less affected than the mean
    by one unlucky run (e.g. the laptop doing something else at the time)."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, help="results sub-folder")
    a = ap.parse_args()
    res = ROOT / "results" / a.out
    s = pd.read_csv(res / "summary.csv")
    tp = pd.read_csv(res / "throughput.csv") if (res / "throughput.csv").exists() else None
    bd = pd.read_csv(res / "build.csv") if (res / "build.csv").exists() else None
    dr = pd.read_csv(res / "drift.csv") if (res / "drift.csv").exists() else None

    out = [f"# Results: {a.out}", ""]
    backend = s["backend"].iloc[0] if "backend" in s else "?"
    storage = s["storage"].iloc[0] if "storage" in s else "?"
    out += [f"Index backend: **{backend}**; storage: **{storage}**. "
            f"Repeats combined by median; latency is per query, sequential, in milliseconds.", ""]

    g = (s.groupby(["size", "N", "workload", "strategy", "p"])
          .agg(recall=("recall_at_k", "median"), p50=("p50_ms", "median"), p99=("p99_ms", "median"),
               nodes=("nodes_mean", "median"), kb=("bytes_per_query", "median"),
               hot=("busiest_shard_share", "median"))
          .reset_index())
    if tp is not None:
        q = (tp.groupby(["size", "N", "workload", "strategy", "p", "concurrency"]).qps.median()
               .reset_index())
        top_c = q.concurrency.max()
        q = q[q.concurrency == top_c][["size", "N", "workload", "strategy", "p", "qps"]]
        g = g.merge(q, on=["size", "N", "workload", "strategy", "p"], how="left")
    g["kb"] = (g["kb"] / 1024).round(1)
    for c in ("recall", "hot"):
        g[c] = g[c].round(3)
    for c in ("p50", "p99"):
        g[c] = g[c].round(2)
    if "qps" in g:
        g["qps"] = g["qps"].round(0).astype("Int64")
    g["strategy"] = g.apply(lambda r: "hash (all N)" if r.strategy == "hash" else f"cluster p={r.p}", axis=1)
    g = g.drop(columns=["p"])
    rename = {"size": "vectors", "recall": "recall@10", "p50": "p50 ms", "p99": "p99 ms",
              "nodes": "shards asked", "kb": "KB/query", "hot": "busiest shard share",
              "qps": f"QPS @{tp.concurrency.max() if tp is not None else ''} clients"}
    g = g.rename(columns=rename)

    for (size, wl), part in g.groupby(["vectors", "workload"]):
        out += [f"## {size:,} vectors, {wl} queries", "",
                fmt_table(part.drop(columns=["vectors", "workload"])), ""]

    # Key findings, computed rather than written by hand.
    out += ["## Key findings", ""]
    u = s[s.workload == "uniform"]
    for (size, n), part in u.groupby(["size", "N"]):
        h = part[part.strategy == "hash"]
        c = part[part.strategy == "cluster"]
        if h.empty or c.empty:
            continue
        hr, hl = h.recall_at_k.median(), h.p50_ms.median()
        line = f"- **{size:,} vectors, N={n}:** hash recall {hr:.3f} at {hl:.2f} ms."
        for p, cp in c.groupby("p"):
            line += (f" Cluster p={p}: recall {cp.recall_at_k.median():.3f} "
                     f"({cp.recall_at_k.median() - hr:+.3f}), {cp.p50_ms.median():.2f} ms "
                     f"({(cp.p50_ms.median() / hl - 1) * 100:+.0f}%).")
        out.append(line)
    if tp is not None:
        top_c = tp.concurrency.max()
        for (size, n), part in tp[(tp.workload == "uniform") & (tp.concurrency == top_c)].groupby(["size", "N"]):
            h = part[part.strategy == "hash"].qps.median()
            c1 = part[(part.strategy == "cluster") & (part.p == 1)].qps.median()
            if pd.notna(h) and pd.notna(c1):
                out.append(f"- **Throughput, {size:,} vectors, N={n}, {top_c} clients:** "
                           f"cluster p=1 {c1:,.0f} QPS vs hash {h:,.0f} QPS ({c1 / h:.1f}x).")
    if dr is not None and len(dr):
        last = dr.sort_values("batch").groupby(["size", "N", "strategy"]).tail(1)
        for (size, n), part in last.groupby(["size", "N"]):
            bits = [f"{r.strategy} CV {r.size_cv:.3f}, recall on new topics {r.drift_query_recall:.3f}"
                    for r in part.itertuples()]
            out.append(f"- **Drift, {size:,} vectors, N={n}** (after inserting new-topic data): "
                       + "; ".join(bits) + ".")
    if bd is not None:
        out += ["", "## Load and build", "",
                fmt_table(bd[["strategy", "N", "size", "storage", "load_wall_s",
                              "pg_index_build_wall_s", "size_cv"]].round(3)), ""]
    (res / "SUMMARY.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("wrote", res / "SUMMARY.md")


if __name__ == "__main__":
    main()
