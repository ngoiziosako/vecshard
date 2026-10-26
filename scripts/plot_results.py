"""Turn results/*.csv into figures (results/plots/*.png).

    python scripts/plot_results.py

Repeats are combined by their median; error bars show min-max across repeats.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "results"
OUT = RES / "plots"
COLORS = {"hash": "#2a6fdb", "cluster": "#d9822b"}


def label(row) -> str:
    """Short name of a strategy setting: "hash (all N)" or "cluster p=<p>"."""
    return "hash (all N)" if row["strategy"] == "hash" else f"cluster p={row['p']}"


def save(fig, name: str) -> None:
    """Save a figure to the plots folder (OUT) and close it to free memory."""
    OUT.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(OUT / name, dpi=150)
    plt.close(fig)
    print("wrote", OUT / name)


def recall_vs_fanout(s: pd.DataFrame) -> None:
    """Headline figure: how much recall each strategy buys per shard contacted."""
    d = s[s.workload == "uniform"]
    for size, ds in d.groupby("size"):
        g = ds.groupby(["N", "strategy", "p"]).agg(recall=("recall_at_k", "median"),
                                                   nodes=("nodes_mean", "median")).reset_index()
        Ns = sorted(g.N.unique())
        fig, axes = plt.subplots(1, len(Ns), figsize=(4.2 * len(Ns), 3.6), sharey=True, squeeze=False)
        for ax, n in zip(axes[0], Ns):
            for strat, gs in g[g.N == n].groupby("strategy"):
                gs = gs.sort_values("nodes")
                ax.plot(gs.nodes, gs.recall, "o-", color=COLORS[strat], label=strat)
                for _, r in gs.iterrows():
                    ax.annotate(f"p={r.p}", (r.nodes, r.recall), textcoords="offset points",
                                xytext=(4, -10), fontsize=8)
            ax.set_title(f"N = {n} shards")
            ax.set_xlabel("shards contacted per query")
            ax.grid(alpha=0.3)
        axes[0][0].set_ylabel("recall@10")
        axes[0][0].legend()
        fig.suptitle(f"Recall vs fan-out ({size:,} vectors)")
        save(fig, f"recall_vs_fanout_size{size}.png")


def latency_bars(s: pd.DataFrame) -> None:
    """Typical (p50) and tail (p99) latency per setting, one chart per size and workload.

    The tail matters because hash must wait for the slowest of N shards on every query."""
    for (size, wl), ds in s.groupby(["size", "workload"]):
        g = ds.groupby(["N", "strategy", "p"]).agg(p50=("p50_ms", "median"), p99=("p99_ms", "median"),
                                                   p99_lo=("p99_ms", "min"), p99_hi=("p99_ms", "max")).reset_index()
        g["name"] = g.apply(label, axis=1)
        Ns = sorted(g.N.unique())
        fig, axes = plt.subplots(1, len(Ns), figsize=(4.5 * len(Ns), 3.8), sharey=True, squeeze=False)
        for ax, n in zip(axes[0], Ns):
            gn = g[g.N == n].reset_index(drop=True)
            x = range(len(gn))
            cols = [COLORS[st] for st in gn.strategy]
            ax.bar([i - 0.2 for i in x], gn.p50, width=0.4, color=cols, alpha=0.55, label="p50")
            ax.bar([i + 0.2 for i in x], gn.p99, width=0.4, color=cols, label="p99",
                   yerr=[gn.p99 - gn.p99_lo, gn.p99_hi - gn.p99], capsize=3)
            ax.set_xticks(list(x), gn.name, rotation=30, ha="right", fontsize=8)
            ax.set_title(f"N = {n}")
            ax.grid(axis="y", alpha=0.3)
        axes[0][0].set_ylabel("query latency (ms)")
        axes[0][0].legend()
        fig.suptitle(f"Latency, {wl} queries ({size:,} vectors)")
        save(fig, f"latency_{wl}_size{size}.png")


def throughput(t: pd.DataFrame) -> None:
    """Queries per second as more clients send queries at once.

    Asking fewer shards per query (cluster p=1) leaves the other shards free for
    other queries, which is where clustering's throughput advantage comes from."""
    for (size, wl), ds in t.groupby(["size", "workload"]):
        g = ds.groupby(["N", "strategy", "p", "concurrency"]).qps.median().reset_index()
        Ns = sorted(g.N.unique())
        fig, axes = plt.subplots(1, len(Ns), figsize=(4.2 * len(Ns), 3.6), sharey=True, squeeze=False)
        for ax, n in zip(axes[0], Ns):
            for (strat, p), gs in g[g.N == n].groupby(["strategy", "p"]):
                name = "hash" if strat == "hash" else f"cluster p={p}"
                ax.plot(gs.concurrency, gs.qps, "o-", color=COLORS[strat],
                        alpha=1.0 if strat == "hash" or p == 1 else 0.6, label=name)
            ax.set_xscale("log", base=2)
            ax.set_xlabel("concurrent clients")
            ax.set_title(f"N = {n}")
            ax.grid(alpha=0.3)
        axes[0][0].set_ylabel("queries per second")
        axes[0][0].legend(fontsize=8)
        fig.suptitle(f"Throughput, {wl} queries ({size:,} vectors)")
        save(fig, f"throughput_{wl}_size{size}.png")


def hot_spots(s: pd.DataFrame) -> None:
    """Share of queries that hit the busiest shard (1/N would be perfectly even).

    Clustering's risk: popular topics live on one shard, which then becomes the bottleneck."""
    g = s.groupby(["workload", "N", "strategy", "p"]).busiest_shard_share.median().reset_index()
    g["name"] = g.apply(label, axis=1)
    fig, ax = plt.subplots(figsize=(7, 3.8))
    for i, ((n, wl), gs) in enumerate(g.groupby(["N", "workload"])):
        ax.scatter(gs.name, gs.busiest_shard_share, label=f"N={n}, {wl}",
                   marker="o" if wl == "uniform" else "^")
    ax.set_ylabel("share of queries hitting the busiest shard")
    ax.tick_params(axis="x", rotation=30)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)
    ax.set_title("Hot spots: how unevenly queries load the shards")
    save(fig, "hot_spots.png")


def drift(dr: pd.DataFrame) -> None:
    """Recall on new-topic queries and shard imbalance as new-topic data is inserted.

    Hash is unaffected by what the data is about; clustering's k-means centres
    were learnt before the new topics existed, so it can become uneven."""
    for size, ds in dr.groupby("size"):
        fig, (a1, a2) = plt.subplots(1, 2, figsize=(9, 3.6))
        for (strat, n), g in ds.groupby(["strategy", "N"]):
            style = "-" if n == ds.N.max() else "--"
            a1.plot(g.batch, g.drift_query_recall, style, marker="o", color=COLORS[strat],
                    label=f"{strat}, N={n}")
            a2.plot(g.batch, g.size_cv, style, marker="o", color=COLORS[strat], label=f"{strat}, N={n}")
        a1.set_title("Recall on new-topic queries")
        a1.set_xlabel("drift batch inserted")
        a2.set_title("Shard size imbalance (CV)")
        a2.set_xlabel("drift batch inserted")
        for a in (a1, a2):
            a.grid(alpha=0.3)
        a1.legend(fontsize=8)
        fig.suptitle(f"Maintenance cost: data drift ({size:,} base vectors)")
        save(fig, f"drift_size{size}.png")


def main() -> None:
    """Draw every figure that the available CSVs allow, then write results_table.csv."""
    import argparse
    global RES, OUT
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", help="results sub-folder used with run_benchmark.py --out")
    a = ap.parse_args()
    if a.out:
        RES = ROOT / "results" / a.out
        OUT = RES / "plots"
    if not (RES / "summary.csv").exists():
        raise SystemExit("no results yet: run scripts/run_benchmark.py first")
    s = pd.read_csv(RES / "summary.csv")
    recall_vs_fanout(s)
    latency_bars(s)
    hot_spots(s)
    if (RES / "throughput.csv").exists():
        throughput(pd.read_csv(RES / "throughput.csv"))
    if (RES / "drift.csv").exists():
        drift(pd.read_csv(RES / "drift.csv"))

    # One compact table of results.
    table = (s.groupby(["size", "N", "workload", "strategy", "p"])
              .agg(recall=("recall_at_k", "median"), p50_ms=("p50_ms", "median"),
                   p99_ms=("p99_ms", "median"), nodes=("nodes_mean", "median"),
                   bytes_per_query=("bytes_per_query", "median"),
                   busiest_shard=("busiest_shard_share", "median"))
              .round(3).reset_index())
    table.to_csv(RES / "results_table.csv", index=False)
    print("wrote", RES / "results_table.csv")


if __name__ == "__main__":
    main()
