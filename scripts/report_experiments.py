"""Turn the follow-up experiments into plots and one readable report.

    python scripts/report_experiments.py

Reads results/exp1_* ... results/exp6_docker (whichever exist) and writes, for
each experiment, results/<exp>/plots/*.png and results/<exp>/RESULTS.md, plus
results/EXPERIMENTS.md with all of them in order. Repeats are combined by median.
Every file name starts with the experiment number, so they never get mixed up.

Layout of this file: shared helpers first (styles, table, reading and
summarising CSVs), then one function per experiment, exp1() ... exp8(), each
returning that experiment's markdown (or None if its results folder is
missing), then main(), which writes the files. Set VECSHARD_RESULTS to read
and write a different results folder.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))   # find tradeoff_analysis from any cwd
import tradeoff_analysis as T  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RES = Path(os.environ.get("VECSHARD_RESULTS", ROOT / "results"))

# ------------------------------------------------------------ shared helpers
# Validated categorical colours (blue, orange, aqua) + a marker per strategy, so
# identity never relies on colour alone.
STYLE = {"hash": ("#2a78d6", "o"), "cluster": ("#eb6834", "s"), "adaptive": ("#1baf7a", "^")}
NET_NAMES = {(0.0, 0.0): "no delay", (2.0, 0.0): "steady (+2 ms)", (1.0, 2.0): "busy (+1 ms, random avg 2 ms)"}
INK, MUTED = "#222222", "#777777"
# Cluster p=1..4: a dash pattern and a marker fill each (see line_style).
LINESTYLE = {1: ":", 2: "--", 3: "-.", 4: (0, (5, 1, 1, 1, 1, 1))}
FILL = {1: "none", 2: "full", 3: "left", 4: "bottom"}

# DataFrame -> markdown table. One implementation, shared with tradeoff_analysis.py.
table = T.md_table


def line_style(strategy: str, p) -> dict:
    """Hash solid; each cluster p gets its own dash pattern and marker fill, so lines
    stay tellable apart without colour."""
    col, mk = STYLE[strategy]
    if strategy == "hash":
        return dict(color=col, marker=mk, linestyle="-")
    p = int(p)
    return dict(color=col, marker=mk, linestyle=LINESTYLE.get(p, "--"), fillstyle=FILL.get(p, "full"))


def end_label(ax, x, y, text) -> None:
    """Write a line's name next to its last point (easier to read than a legend)."""
    ax.annotate(text, (x, y), xytext=(5, 0), textcoords="offset points", va="center",
                fontsize=7, color=MUTED)


def net_name(d, j) -> str:
    """Readable name of a simulated network: fixed delay d ms plus random jitter averaging j ms."""
    return NET_NAMES.get((float(d), float(j)), f"+{d:g} ms, random avg {j:g} ms")


def style_axes(ax) -> None:
    """The common look of every chart: light grid, no top/right frame, muted ticks."""
    ax.grid(alpha=0.25, linewidth=0.6)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.tick_params(colors=MUTED, labelsize=8)


def save(fig, folder: Path, name: str) -> str:
    """Save a figure as folder/plots/<name>; return the relative path for a markdown link."""
    out = folder / "plots"
    out.mkdir(parents=True, exist_ok=True)
    if not fig.legends:
        fig.tight_layout()
    fig.savefig(out / name, dpi=150)
    plt.close(fig)
    return f"plots/{name}"


def read(folder: Path, name: str) -> pd.DataFrame | None:
    """folder/name as a DataFrame, or None if that file does not exist (experiment not run)."""
    p = folder / name
    return pd.read_csv(p) if p.exists() else None


def add_variant(df: pd.DataFrame) -> pd.DataFrame:
    """Copy of df with the columns newer runs have: "variant" label and network delay/jitter.

    Older result folders were written before these columns existed."""
    df = df.copy()
    if "variant" not in df:
        df["variant"] = np.where(df.strategy == "hash", "hash (all N)", "cluster p=" + df.p.astype(str))
    for c in ("delay_ms", "jitter_ms"):
        if c not in df:
            df[c] = 0.0
    return df


def runs_note(s: pd.DataFrame | None, tp: pd.DataFrame | None) -> str:
    """How many measurements stand behind each number, read from the data:
    "Latency and recall: median of 3 runs. Throughput: one measurement per setting." """
    def reps(df, col):
        return int(df[col].nunique()) if df is not None and col in df and len(df) else 1
    k, m = reps(s, "rep"), reps(tp, "tp_rep")
    lat = f"median of {k} runs" if k > 1 else "one run"
    thr = f"median of {m} measurements" if m > 1 else "one measurement per setting"
    return f"Latency and recall: {lat}. Throughput: {thr}."


def summarise(s: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    """Median over repeats of recall, p50, p99, shards asked and bytes, per `keys` group."""
    return (s.groupby(keys, dropna=False)
             .agg(recall=("recall_at_k", "median"), p50=("p50_ms", "median"),
                  p99=("p99_ms", "median"), shards=("nodes_mean", "median"),
                  kb=("bytes_per_query", "median"))
             .reset_index())


def qps_at(tp: pd.DataFrame, keys: list[str], conc: int | None = None) -> pd.DataFrame:
    """Median QPS per `keys` group at `conc` clients (default: the most clients measured).

    The result column is named "qps@<clients>"."""
    c = conc or tp.concurrency.max()
    return (tp[tp.concurrency == c].groupby(keys, dropna=False).qps.median()
              .rename(f"qps@{c}").reset_index())


# --------------------------------------------------------------------- exp 1
def exp1() -> str | None:
    """Reruns of two odd earlier results (FAISS skewed throughput; pgvector build time and tail)."""
    fa, pg = RES / "exp1_rerun_faiss_500k_n2", RES / "exp1_rerun_pgvector_100k_n2"
    if not fa.exists() and not pg.exists():
        return None
    md = ["# Experiment 1 - reruns of the odd results", ""]
    if (fa / "throughput.csv").exists():
        new = pd.read_csv(fa / "throughput.csv")
        old = read(RES / "msmarco_faiss_pg", "throughput.csv")
        rows = []
        for (wl, c), g in new.groupby(["workload", "concurrency"]):
            o = np.nan
            if old is not None:
                oo = old[(old.strategy == "hash") & (old.N == 2) & (old["size"] == 500000) &
                         (old.workload == wl) & (old.concurrency == c)]
                o = oo.qps.median() if len(oo) else np.nan
            rows.append({"workload": wl, "clients": c, "before (1 run)": round(o) if pd.notna(o) else "",
                         "rerun median": round(g.qps.median()),
                         "rerun min-max": f"{g.qps.min():.0f}-{g.qps.max():.0f}"})
        t = pd.DataFrame(rows)
        md += ["## 1a. FAISS + PostgreSQL storage, 500K vectors, 2 shards, hash",
               "Earlier, skewed queries reached only 286 QPS at 16 clients versus 695 for uniform. "
               "Rerun with each throughput point measured 3 times:", "", table(t), ""]
        sk = new[(new.workload == "skewed") & (new.concurrency == new.concurrency.max())].qps.median()
        un = new[(new.workload == "uniform") & (new.concurrency == new.concurrency.max())].qps.median()
        verdict = ("**The low skewed number was not reproduced in this rerun**, so use the rerun value. "
                   "(One rerun cannot show what caused the earlier number.)" if sk >= 0.8 * un else
                   "**The gap is still there in this rerun**, so it is probably an effect of the skewed "
                   "query mix.")
        md += [f"Skewed {sk:.0f} vs uniform {un:.0f} QPS at {new.concurrency.max()} clients. {verdict}", ""]
        s = read(fa, "summary.csv")
        if s is not None:
            g = summarise(add_variant(s), ["workload"])
            md += ["Latency (median of 3 runs):", "",
                   table(g[["workload", "recall", "p50", "p99"]].round(3)), ""]
    if (pg / "build.csv").exists():
        b = pd.read_csv(pg / "build.csv")
        s = add_variant(pd.read_csv(pg / "summary.csv"))
        old_b = read(RES / "msmarco_pgvector", "build.csv")
        old_s = read(RES / "msmarco_pgvector", "summary.csv")
        old_build = (old_b[(old_b.strategy == "hash") & (old_b.N == 2)].pg_index_build_wall_s.iloc[0]
                     if old_b is not None else np.nan)
        md += ["## 1b. pgvector inside PostgreSQL, 100K vectors, 2 shards, hash",
               f"Index build: before **{old_build:.0f} s**, rerun **{b.pg_index_build_wall_s.iloc[0]:.0f} s** "
               "(the other three builds in the original run took 57-81 s).", ""]
        rows = []
        for wl, g in s.groupby("workload"):
            o = old_s[(old_s.strategy == "hash") & (old_s.N == 2) & (old_s.workload == wl)] \
                if old_s is not None else pd.DataFrame()
            rows.append({"workload": wl, "p99 before (3 runs)": ", ".join(f"{x:.1f}" for x in o.p99_ms),
                         "p99 rerun (3 runs)": ", ".join(f"{x:.1f}" for x in g.p99_ms),
                         "p50 rerun": f"{g.p50_ms.median():.2f}", "recall": f"{g.recall_at_k.median():.3f}"})
        md += ["Tail latency (p99, ms) for each of the 3 repeats:", "", table(pd.DataFrame(rows)), ""]
    return "\n".join(md)


# --------------------------------------------------------------------- exp 2
def exp2() -> str | None:
    """Simulated network delay: latency vs N under no / steady / busy network, checked against theory."""
    f = RES / "exp2_network_delay"
    s = read(f, "summary.csv")
    if s is None:
        return None
    s = add_variant(s)
    tp = read(f, "throughput.csv")
    g = summarise(s, ["N", "strategy", "p", "variant", "delay_ms", "jitter_ms"])
    nets = g[["delay_ms", "jitter_ms"]].drop_duplicates().sort_values(["jitter_ms", "delay_ms"]).values.tolist()
    Ns = sorted(g.N.unique())
    md = ["# Experiment 2 - simulated network delay", "",
          "Every shard call waits before answering: *no delay*; *steady* (+2 ms every call); "
          "*busy* (+1 ms plus a random wait averaging 2 ms - most calls quick, a few slow). "
          "100K MS MARCO vectors, FAISS search + PostgreSQL storage, uniform queries. "
          + runs_note(s, tp), ""]
    plots = []
    for metric, lab in (("p50", "typical latency p50 (ms)"), ("p99", "tail latency p99 (ms)")):
        fig, axes = plt.subplots(1, len(nets), figsize=(4.3 * len(nets), 3.6), sharey=True, squeeze=False)
        for ax, (d, j) in zip(axes[0], nets):
            part = g[(g.delay_ms == d) & (g.jitter_ms == j)]
            for v, gv in part.groupby("variant"):
                gv = gv.sort_values("N")
                ax.plot(gv.N, gv[metric], linewidth=2, markersize=6, label=v,
                        **line_style(gv.strategy.iloc[0], gv.p.iloc[0]))
                end_label(ax, gv.N.iloc[-1], gv[metric].iloc[-1], v.replace(" (all N)", ""))
            ax.set_title(net_name(d, j), fontsize=10, color=INK)
            ax.set_xlabel("shards (N)", color=MUTED, fontsize=9)
            ax.set_xticks(Ns)
            ax.set_xlim(min(Ns) - 0.4, max(Ns) * 1.25)
            style_axes(ax)
        axes[0][0].set_ylabel(lab, color=MUTED, fontsize=9)
        axes[0][-1].legend(fontsize=8, frameon=False)
        fig.suptitle(f"Exp 2: {lab.split(' (')[0]} as the cluster grows, under three network conditions",
                     fontsize=11, color=INK)
        plots.append(save(fig, f, f"exp2_{metric}_vs_shards_by_network.png"))
    # Headline table: hash vs cluster p=1 per N and network.
    rows = []
    for (d, j) in nets:
        for n in Ns:
            h = g[(g.N == n) & (g.strategy == "hash") & (g.delay_ms == d) & (g.jitter_ms == j)]
            c = g[(g.N == n) & (g.variant == "cluster p=1") & (g.delay_ms == d) & (g.jitter_ms == j)]
            c2 = g[(g.N == n) & (g.variant == "cluster p=2") & (g.delay_ms == d) & (g.jitter_ms == j)]
            if h.empty or c.empty:
                continue
            row = {"network": net_name(d, j), "N": n,
                   "hash p50 / p99": f"{h.p50.iloc[0]:.2f} / {h.p99.iloc[0]:.2f}",
                   "cluster p=1 p50 / p99": f"{c.p50.iloc[0]:.2f} / {c.p99.iloc[0]:.2f}",
                   "cluster p=2 p50 / p99": (f"{c2.p50.iloc[0]:.2f} / {c2.p99.iloc[0]:.2f}" if len(c2) else ""),
                   "hash recall": f"{h.recall.iloc[0]:.3f}", "cluster p=1 recall": f"{c.recall.iloc[0]:.3f}"}
            if tp is not None:
                tq = add_variant(tp)
                q = tq[(tq.N == n) & (tq.delay_ms == d) & (tq.jitter_ms == j) &
                       (tq.concurrency == tq.concurrency.max())].groupby("variant").qps.median()
                row["QPS hash / cluster p=1"] = (f"{q.get('hash (all N)', np.nan):.0f} / "
                                                 f"{q.get('cluster p=1', np.nan):.0f}")
            rows.append(row)
    md += ["Latency in ms (p50 / p99), recall@10, and throughput at the highest client count:", "",
           table(pd.DataFrame(rows)), ""]
    # Computed findings.
    try:
        busy = [x for x in nets if x[1] > 0]
        if busy:
            d, j = busy[0]
            h = g[(g.strategy == "hash") & (g.delay_ms == d) & (g.jitter_ms == j)].set_index("N")
            c = g[(g.variant == "cluster p=1") & (g.delay_ms == d) & (g.jitter_ms == j)].set_index("N")
            h0 = g[(g.strategy == "hash") & (g.delay_ms == 0) & (g.jitter_ms == 0)].set_index("N")
            lines = []
            for n in Ns:
                if n in h.index and n in c.index:
                    lines.append(f"N={n}: hash p99 {h.p99[n]:.1f} ms vs cluster p=1 {c.p99[n]:.1f} ms "
                                 f"({h.p99[n] / c.p99[n]:.1f}x)")
            md += ["**On the busy network:** " + "; ".join(lines) + ".", ""]
            if len(h0):
                md += ["For reference, the 'slowest of N' rule: with a random wait averaging "
                       f"{j:g} ms per call, the slowest of N calls averages about {j:g} x (1 + 1/2 + ... + 1/N) ms "
                       "extra - " + ", ".join(f"N={n}: {j * sum(1 / i for i in range(1, n + 1)):.1f} ms"
                                              for n in Ns) +
                       ". Hash always waits for the slowest of N; cluster p=1 waits for one call. "
                       "The check below shows this rule over-predicts what was measured.", ""]
    except Exception as e:  # noqa: BLE001
        md += [f"(finding skipped: {e})", ""]
    # Check against theory: extra AVERAGE latency the busy network adds, measured vs predicted.
    try:
        busy = [x for x in nets if x[1] > 0]
        if busy and "mean_ms" in s:
            d, j = busy[0]
            m = s.groupby(["variant", "strategy", "p", "N", "delay_ms", "jitter_ms"]).mean_ms.median()
            m = m.reset_index()
            rows = []
            for (v, st, p, n), gv in m.groupby(["variant", "strategy", "p", "N"]):
                base = gv[(gv.delay_ms == 0) & (gv.jitter_ms == 0)].mean_ms
                bz = gv[(gv.delay_ms == d) & (gv.jitter_ms == j)].mean_ms
                if base.empty or bz.empty:
                    continue
                calls = n if st == "hash" else p
                pred = d + j * sum(1 / i for i in range(1, calls + 1))
                rows.append({"N": n, "variant": v, "calls waited for": calls,
                             "measured extra (ms)": round(bz.iloc[0] - base.iloc[0], 2),
                             "predicted extra (ms)": round(pred, 2)})
            if rows:
                md += ["**Check against theory** (average latency added by the busy network). The wait for "
                       "the slowest of k independent random delays, each averaging "
                       f"{j:g} ms, averages {j:g} x (1 + 1/2 + ... + 1/k) ms - the classic 'maximum of k "
                       "claims' result. Predicted = fixed part + that:", "",
                       table(pd.DataFrame(rows).sort_values(["N", "calls waited for"])), "",
                       "**The formula over-predicts for hash**: measured extra latency is well below "
                       "predicted at 4 and 8 shards. Without any delay, latency on this laptop already grows "
                       "about linearly with the number of shards asked, which fits shards sharing 4 CPU "
                       "threads (and a fixed cost per shard call) rather than waiting for one slow shard. So "
                       "'waiting for the slowest shard' is one possible mechanism here, not a confirmed "
                       "explanation of why hash is slower; separating the two needs separate machines.", ""]
    except Exception as e:  # noqa: BLE001
        md += [f"(theory check skipped: {e})", ""]
    md += [f"![]({p})" for p in plots] + [""]
    return "\n".join(md)


# --------------------------------------------------------------------- exp 3
def exp3() -> str | None:
    """2, 4 and 8 shards: recall per shard asked, latency and throughput as N grows, drift."""
    f = RES / "exp3_eight_shards"
    s = read(f, "summary.csv")
    if s is None:
        return None
    s = add_variant(s)
    tp = read(f, "throughput.csv")
    g = summarise(s[s.workload == "uniform"], ["N", "strategy", "p", "variant"])
    if tp is not None:
        g = g.merge(qps_at(add_variant(tp)[lambda d: d.workload == "uniform"], ["N", "variant"]),
                    on=["N", "variant"], how="left")
    Ns = sorted(g.N.unique())
    md = ["# Experiment 3 - eight shards", "",
          "2, 4 and 8 shards on 100K MS MARCO vectors, FAISS search + PostgreSQL storage. "
          + runs_note(s, tp) + " The laptop has 4 CPU threads, so at N=8 two shards share each thread: "
          "treat the 8-shard latency as pessimistic.", ""]
    # recall vs shards asked, one panel per N
    fig, axes = plt.subplots(1, len(Ns), figsize=(4.0 * len(Ns), 3.6), sharey=True, squeeze=False)
    for ax, n in zip(axes[0], Ns):
        part = g[g.N == n]
        c = part[part.strategy == "cluster"].sort_values("shards")
        h = part[part.strategy == "hash"]
        ax.plot(c.shards, c.recall, marker=STYLE["cluster"][1], color=STYLE["cluster"][0], linewidth=2,
                label="cluster (p = shards asked)")
        ax.plot(h.shards, h.recall, marker=STYLE["hash"][1], color=STYLE["hash"][0], linestyle="none",
                markersize=8, label="hash (asks all)")
        for _, r in c.iterrows():
            ax.annotate(f"p={r.p}", (r.shards, r.recall), xytext=(4, -11), textcoords="offset points",
                        fontsize=8, color=MUTED)
        ax.set_title(f"N = {n} shards", fontsize=10, color=INK)
        ax.set_xlabel("shards asked per query", color=MUTED, fontsize=9)
        ax.margins(y=0.1)
        style_axes(ax)
    axes[0][0].set_ylabel("recall@10", color=MUTED, fontsize=9)
    axes[0][0].legend(fontsize=8, frameon=False, loc="lower right")
    fig.suptitle("Exp 3: recall bought per shard asked, 2 / 4 / 8 shards", fontsize=11, color=INK)
    plots = [save(fig, f, "exp3_recall_vs_shards_asked.png")]
    # p50 and QPS vs N
    qcol = [c for c in g.columns if c.startswith("qps@")]
    fig, axes = plt.subplots(1, 2 if qcol else 1, figsize=(9, 3.6), squeeze=False)
    for v, gv in g.groupby("variant"):
        if v not in ("hash (all N)", "cluster p=1", "cluster p=2"):
            continue
        gv = gv.sort_values("N")
        st = line_style(gv.strategy.iloc[0], gv.p.iloc[0])
        axes[0][0].plot(gv.N, gv.p50, linewidth=2, label=v, **st)
        end_label(axes[0][0], gv.N.iloc[-1], gv.p50.iloc[-1], v.replace(" (all N)", ""))
        if qcol:
            axes[0][1].plot(gv.N, gv[qcol[0]], linewidth=2, label=v, **st)
            end_label(axes[0][1], gv.N.iloc[-1], gv[qcol[0]].iloc[-1], v.replace(" (all N)", ""))
    axes[0][0].set_ylabel("p50 latency (ms)", color=MUTED, fontsize=9)
    if qcol:
        axes[0][1].set_ylabel(f"queries per second ({qcol[0].split('@')[1]} clients)", color=MUTED, fontsize=9)
    for ax in axes[0]:
        ax.set_xlabel("shards (N)", color=MUTED, fontsize=9)
        ax.set_xticks(Ns)
        ax.set_xlim(min(Ns) - 0.4, max(Ns) * 1.3)
        style_axes(ax)
    axes[0][0].legend(fontsize=8, frameon=False)
    fig.suptitle("Exp 3: latency and throughput as shards are added", fontsize=11, color=INK)
    plots.append(save(fig, f, "exp3_latency_and_qps_vs_shards.png"))
    show = g[["N", "variant", "recall", "p50", "p99", "shards", "kb"] + qcol].copy()
    for q in qcol:
        show[q] = show[q].round(0).astype("Int64")
    show[["recall"]] = show[["recall"]].round(3)
    show[["p50", "p99", "kb"]] = show[["p50", "p99", "kb"]].round(2)
    show["kb"] = (show["kb"] / 1024).round(1)
    show = show.rename(columns={"kb": "KB/query", "shards": "shards asked", "p50": "p50 ms", "p99": "p99 ms"})
    md += ["Uniform queries:", "", table(show), ""]
    dr = read(f, "drift.csv")
    if dr is not None:
        last = dr.sort_values("batch").groupby(["N", "strategy"]).tail(1).sort_values(["N", "strategy"])
        first = dr[dr.batch == 1].set_index(["N", "strategy"])
        rows = [{"N": r.N, "strategy": r.strategy,
                 "size CV after batch 1": round(first.loc[(r.N, r.strategy)].size_cv, 3),
                 "size CV after all new data": round(r.size_cv, 3),
                 "biggest shard share": f"{r.max_shard_share:.1%} (even = {1 / r.N:.1%})",
                 "recall on new topics": round(r.drift_query_recall, 3)} for r in last.itertuples()]
        md += ["After 20K new-topic vectors arrive (cluster probes p=2):", "", table(pd.DataFrame(rows)), ""]
    md += [f"![]({p})" for p in plots] + [""]
    return "\n".join(md)


# --------------------------------------------------------------------- exp 4
def exp4() -> str | None:
    """Adaptive probing vs fixed p: recall against average shards asked, and the p99 price."""
    f = RES / "exp4_adaptive_probing"
    s = read(f, "summary.csv")
    if s is None:
        return None
    s = add_variant(s)
    if "second_round_share" not in s:
        s["second_round_share"] = 0.0
    g = (s.groupby(["N", "strategy", "variant", "margin", "delay_ms", "jitter_ms"], dropna=False)
          .agg(recall=("recall_at_k", "median"), p50=("p50_ms", "median"), p99=("p99_ms", "median"),
               shards=("nodes_mean", "median"), second=("second_round_share", "median"))
          .reset_index())
    nets = g[["delay_ms", "jitter_ms"]].drop_duplicates().sort_values("jitter_ms").values.tolist()
    Ns = sorted(g.N.unique())
    md = ["# Experiment 4 - adaptive probing", "",
          "Rule: ask the nearest shard first. Then also ask any other shard whose closest cluster "
          "centre is nearly as similar to the query as the 10th answer already found (within a "
          "margin m). Bigger m = a second round more often. Margins were picked on 500 held-out "
          "queries (scripts/calibrate_adaptive.py), not on the test queries. 100K vectors, uniform "
          "queries. " + runs_note(s, read(f, "throughput.csv")), ""]
    plots = []
    for (d, j) in nets:
        part = g[(g.delay_ms == d) & (g.jitter_ms == j)]
        fig, axes = plt.subplots(1, len(Ns), figsize=(4.6 * len(Ns), 3.8), sharey=True, squeeze=False)
        for ax, n in zip(axes[0], Ns):
            pn = part[part.N == n]
            c = pn[pn.strategy == "cluster"].sort_values("shards")
            a = pn[pn.strategy == "adaptive"].sort_values("shards")
            h = pn[pn.strategy == "hash"]
            ax.plot(c.shards, c.recall, marker="s", color=STYLE["cluster"][0], linewidth=2,
                    label="fixed: cluster p=1,2,3")
            ax.plot(a.shards, a.recall, marker="^", color=STYLE["adaptive"][0], linewidth=2,
                    label="adaptive (margin m)")
            ax.plot(h.shards, h.recall, marker="o", color=STYLE["hash"][0], linestyle="none", markersize=8,
                    label="hash (asks all)")
            for _, r in a.iterrows():
                ax.annotate(f"m={r.margin:g}", (r.shards, r.recall), xytext=(-6, 5), textcoords="offset points",
                            ha="right", fontsize=7, color=MUTED)
            ax.set_title(f"N = {n} shards", fontsize=10, color=INK)
            ax.set_xlabel("average shards asked per query", color=MUTED, fontsize=9)
            style_axes(ax)
        axes[0][0].set_ylabel("recall@10", color=MUTED, fontsize=9)
        axes[0][0].legend(fontsize=8, frameon=False, loc="lower right")
        fig.suptitle(f"Exp 4: recall vs cost, fixed vs adaptive probing - {net_name(d, j)}",
                     fontsize=11, color=INK)
        tag = "nodelay" if j == 0 and d == 0 else "busynet"
        plots.append(save(fig, f, f"exp4_recall_vs_cost_{tag}.png"))
        show = part.copy()
        tp = read(f, "throughput.csv")
        qcol = []
        if tp is not None:
            tq = add_variant(tp)
            tq = tq[(tq.delay_ms == d) & (tq.jitter_ms == j)]
            q = qps_at(tq, ["N", "variant"])
            qcol = [c for c in q.columns if c.startswith("qps@")]
            show = show.merge(q, on=["N", "variant"], how="left")
            for c in qcol:
                show[c] = show[c].round(0).astype("Int64")
        show = show[["N", "variant", "recall", "shards", "second", "p50", "p99"] + qcol].copy()
        show["recall"] = show.recall.round(3)
        show[["shards", "p50", "p99"]] = show[["shards", "p50", "p99"]].round(2)
        show["second"] = (show.second * 100).round(0).astype(int).astype(str) + "%"
        show = show.rename(columns={"shards": "avg shards asked", "second": "queries needing 2nd round",
                                    "p50": "p50 ms", "p99": "p99 ms"})
        md += [f"## Network: {net_name(d, j)}", "", table(show.sort_values(["N", "avg shards asked"])), ""]
        # Computed comparison: adaptive vs the fixed setting with the nearest cost.
        lines = []
        for n in Ns:
            pn = part[part.N == n]
            c = pn[pn.strategy == "cluster"]
            for _, r in pn[pn.strategy == "adaptive"].iterrows():
                # interpolate fixed-p recall at the same average cost
                cc = c.sort_values("shards")
                if len(cc) >= 2 and cc.shards.min() <= r.shards <= cc.shards.max():
                    fixed = float(np.interp(r.shards, cc.shards, cc.recall))
                    lines.append(f"N={n}, m={r.margin:g}: {r.shards:.2f} shards/query, recall "
                                 f"{r.recall:.3f} vs {fixed:.3f} for fixed probing at the same cost "
                                 f"({r.recall - fixed:+.3f})")
        if lines:
            md += ["Adaptive vs fixed probing at equal cost (fixed recall interpolated between p values):", ""]
            md += ["- " + x for x in lines] + [""]
        # The price: a second round means a second trip, which shows in the tail.
        tl = []
        for n in Ns:
            pn = part[part.N == n]
            for _, r in pn[pn.strategy == "adaptive"].iterrows():
                better = pn[(pn.strategy == "cluster") & (pn.recall >= r.recall)].sort_values("shards")
                if len(better):
                    b = better.iloc[0]
                    tl.append(f"N={n}, m={r.margin:g}: recall {r.recall:.3f}, p99 {r.p99:.1f} ms; "
                              f"{b.variant} gets recall {b.recall:.3f} with p99 {b.p99:.1f} ms "
                              f"but asks {b.shards:.0f} shards vs {r.shards:.2f}")
        if tl:
            md += ["The price of the second round - queries that need it wait for two trips, so the "
                   "tail (p99) grows. Compared with the cheapest fixed setting that reaches at least "
                   "the same recall:", ""] + ["- " + x for x in tl] + [""]
    md += [f"![]({p})" for p in plots] + [""]
    return "\n".join(md)


# --------------------------------------------------------------------- exp 5
def exp5() -> str | None:
    """Re-clustering after new topics arrive: none vs incremental vs full, benefit and cost."""
    f = RES / "exp5_recluster"
    rc = read(f, "recluster.csv")
    if rc is None:
        return None
    md = ["# Experiment 5 - re-clustering after new topics arrive", "",
          "100K MS MARCO vectors loaded, then 20K new-topic (TREC-COVID) vectors streamed in. "
          "Then: keep the old clusters (*none*), learn extra clusters from the recent data only "
          "(*incremental*), or redo k-means on everything (*full*). Rebuild time is an upper bound: "
          "every shard is emptied and reloaded (HNSW cannot delete cheaply); a production system would "
          "copy only the moved vectors.", ""]
    rows = []
    order = {"none": 0, "incremental": 1, "full": 2}
    rc = rc.assign(_o=rc.method.map(order)).sort_values(["N", "strategy", "_o", "p"])
    rc = pd.concat([rc[rc.strategy == "cluster"], rc[rc.strategy != "cluster"]]).sort_values("N", kind="stable")
    for r in rc.itertuples():
        rows.append({"N": r.N, "strategy": r.strategy, "method": r.method, "p": r.p,
                     "size CV": round(r.size_cv, 3), "biggest shard": f"{r.max_shard_share:.1%}",
                     "recall normal": round(r.recall_normal, 3),
                     "recall new topic": round(r.recall_new_topic, 3), "p50 ms": round(r.p50_ms, 2),
                     "k-means s": round(r.kmeans_s, 1), "vectors moved": f"{int(r.vectors_moved):,}",
                     "moved": f"{r.moved_share:.1%}", "MB moved": round(r.moved_mb, 1),
                     "rebuild s": round(r.rebuild_s, 1)})
    md += [table(pd.DataFrame(rows)), ""]
    c = rc[(rc.strategy == "cluster") & (rc.p == 2)]
    # Key findings, computed: benefit vs cost of each method, per N.
    lines = []
    for n in sorted(c.N.unique()):
        cn = c[c.N == n].set_index("method")
        if "none" not in cn.index:
            continue
        base = cn.loc["none"]
        bits = []
        for m in ("incremental", "full"):
            if m in cn.index:
                r = cn.loc[m]
                bits.append(f"*{m}* lifts new-topic recall {base.recall_new_topic:.3f} -> "
                            f"{r.recall_new_topic:.3f} and evens the shards (CV {base.size_cv:.3f} -> "
                            f"{r.size_cv:.3f}) by moving {r.moved_share:.0%} of all vectors "
                            f"({r.moved_mb:.0f} MB), k-means {r.kmeans_s:.1f} s")
        if bits:
            lines.append(f"N={n} (p=2): " + "; ".join(bits) + ".")
    if lines:
        md += ["**Key findings:**", ""] + ["- " + x for x in lines] + [
            "- Recall on the *old* (normal) queries stays about the same with either method, and hash "
            "needs none of this - its balance and recall are unaffected by new topics. The price hash "
            "pays instead is asking every shard on every query.", ""]
    h = rc[rc.strategy == "hash"]
    methods = [m for m in ("none", "incremental", "full") if m in set(c.method)]
    Ns = sorted(c.N.unique())
    plots = []
    if len(c):
        cols = {"none": "#9a9a9a", "incremental": STYLE["adaptive"][0], "full": STYLE["cluster"][0]}
        hatch = {"none": "", "incremental": "//", "full": ".."}
        fig, axes = plt.subplots(1, 3, figsize=(12, 3.6))
        w = 0.8 / len(methods)
        for ax, (col, lab) in zip(axes, (("recall_new_topic", "recall on new-topic queries"),
                                         ("recall_normal", "recall on normal queries"),
                                         ("size_cv", "shard size imbalance (CV, lower = even)"))):
            for i, m in enumerate(methods):
                vals = [c[(c.N == n) & (c.method == m)][col].median() for n in Ns]
                x = np.arange(len(Ns)) + (i - (len(methods) - 1) / 2) * w
                ax.bar(x, vals, width=w * 0.92, color=cols[m], hatch=hatch[m], edgecolor="white",
                       linewidth=0.5, label=m)
                for xi, v in zip(x, vals):
                    ax.annotate(f"{v:.3f}" if col != "size_cv" else f"{v:.3f}", (xi, v), xytext=(0, 2),
                                textcoords="offset points", ha="center", fontsize=7, color=MUTED)
            if len(h) and col != "size_cv":
                for k, n in enumerate(Ns):
                    hv = h[h.N == n][col].median()
                    ax.hlines(hv, k - 0.45, k + 0.45, colors=STYLE["hash"][0], linestyles="--", linewidth=1.5,
                              label="hash (reference)" if k == 0 else None)
            ax.set_xticks(range(len(Ns)), [f"N = {n}" for n in Ns])
            ax.set_title(lab, fontsize=10, color=INK)
            style_axes(ax)
            if col != "size_cv":
                lo = min(c[col].min(), h[col].min() if len(h) else 1) - 0.05
                ax.set_ylim(max(0, lo), 1.01)
        hd, lb = axes[0].get_legend_handles_labels()
        fig.legend(hd, lb, loc="lower center", ncol=len(lb), fontsize=8, frameon=False)
        fig.suptitle("Exp 5: what re-clustering gives back (cluster, p=2)", fontsize=11, color=INK)
        fig.tight_layout(rect=(0, 0.08, 1, 1))
        plots.append(save(fig, f, "exp5_recluster_benefit.png"))
        # cost
        cc = c[c.method != "none"]
        if len(cc):
            fig, axes = plt.subplots(1, 2, figsize=(9, 3.4))
            for i, m in enumerate([m for m in methods if m != "none"]):
                x = np.arange(len(Ns)) + (i - 0.5) * 0.4
                mv = [cc[(cc.N == n) & (cc.method == m)].moved_share.median() * 100 for n in Ns]
                tm = [cc[(cc.N == n) & (cc.method == m)].kmeans_s.median() for n in Ns]
                axes[0].bar(x, mv, width=0.37, color=cols[m], hatch=hatch[m], edgecolor="white", label=m)
                axes[1].bar(x, tm, width=0.37, color=cols[m], hatch=hatch[m], edgecolor="white", label=m)
                for xi, v in zip(x, mv):
                    axes[0].annotate(f"{v:.0f}%", (xi, v), xytext=(0, 2), textcoords="offset points",
                                     ha="center", fontsize=7, color=MUTED)
                for xi, v in zip(x, tm):
                    axes[1].annotate(f"{v:.1f}s", (xi, v), xytext=(0, 2), textcoords="offset points",
                                     ha="center", fontsize=7, color=MUTED)
            axes[0].set_title("share of all vectors that must move shard", fontsize=10, color=INK)
            axes[1].set_title("k-means time (s)", fontsize=10, color=INK)
            for ax in axes:
                ax.set_xticks(range(len(Ns)), [f"N = {n}" for n in Ns])
                style_axes(ax)
            axes[0].legend(fontsize=8, frameon=False)
            fig.suptitle("Exp 5: what re-clustering costs", fontsize=11, color=INK)
            plots.append(save(fig, f, "exp5_recluster_cost.png"))
    md += [f"![]({p})" for p in plots] + [""]
    return "\n".join(md)


# --------------------------------------------------------------------- exp 6
def exp6() -> str | None:
    """Shards in Docker containers compared with local processes (Exp 2, no delay), plus the 6b rerun."""
    f = RES / "exp6_docker"
    s = read(f, "summary.csv")
    md = ["# Experiment 6 - shards in Docker containers", ""]
    if s is None:
        md += ["Not run yet. Docker Desktop is not installed on this laptop. Follow "
               "`docker/DOCKER_SETUP.txt`, then run `scripts\\exp6_docker.ps1`; this section fills in "
               "automatically next time `scripts\\report_experiments.py` runs.", ""]
        return "\n".join(md)
    md += ["Each shard in its own Linux container pinned to one CPU core, PostgreSQL 18 + pgvector "
           "0.8.7 in its own container, a container network between them - all on the same laptop "
           "(Docker inside WSL), so this is separate processes and network stacks, not separate "
           "machines. Compared with the local no-delay runs of Experiment 2 (shards as Windows "
           "processes, PostgreSQL 16). 100K vectors, uniform queries. "
           + runs_note(read(f, "summary.csv"), read(f, "throughput.csv")), ""]

    def side_by_side(sd: pd.DataFrame, tpd: pd.DataFrame | None, ns: list[int]) -> pd.DataFrame:
        g = summarise(add_variant(sd)[lambda d: d.workload == "uniform"], ["N", "variant"])
        if tpd is not None:
            g = g.merge(qps_at(add_variant(tpd), ["N", "variant"]), on=["N", "variant"], how="left")
        loc = read(RES / "exp2_network_delay", "summary.csv")
        ltp = read(RES / "exp2_network_delay", "throughput.csv")
        if loc is not None:
            loc = add_variant(loc)
            lg = summarise(loc[(loc.delay_ms == 0) & (loc.jitter_ms == 0)], ["N", "variant"])
            g = g.merge(lg[["N", "variant", "p50", "p99"]].rename(columns={"p50": "local p50", "p99": "local p99"}),
                        on=["N", "variant"], how="left")
            if ltp is not None:
                lt = add_variant(ltp)
                lt = lt[(lt.delay_ms == 0) & (lt.jitter_ms == 0)]
                q = qps_at(lt, ["N", "variant"])
                q.columns = [c if not c.startswith("qps@") else "local " + c for c in q.columns]
                g = g.merge(q, on=["N", "variant"], how="left")
        g = g[g.N.isin(ns)].drop(columns=["shards", "kb"])
        for c in g.columns:
            if c.startswith("qps") or c.startswith("local qps"):
                g[c] = g[c].round(0).astype("Int64")
        g["recall"] = g.recall.round(3)
        for c in ("p50", "p99", "local p50", "local p99"):
            if c in g:
                g[c] = g[c].round(2)
        return g.rename(columns={"p50": "Docker p50 ms", "p99": "Docker p99 ms",
                                 "local p50": "local p50 ms", "local p99": "local p99 ms"}) \
                .rename(columns=lambda c: c.replace("qps@", "Docker QPS@") if c.startswith("qps@") else
                        c.replace("local qps@", "local QPS@"))

    tp = read(f, "throughput.csv")
    md += ["## First Docker run (2 and 4 shards)", "",
           table(side_by_side(s, tp, sorted(s.N.unique()))), ""]
    reps = s[(s.strategy == "hash") & (s.N == 4)].sort_values("rep")
    if len(reps):
        md += ["In this run hash with 4 shards got slower with every repeat (p99 " +
               " -> ".join(f"{x:.0f}" for x in reps.p99_ms) + " ms), and the clustering runs right after "
               "it also slowed in their last repeat - a sign that something else on the laptop was busy "
               "at that time. So the 4-shard part was rerun (6b).", ""]
    f2 = RES / "exp6_docker_rerun_n4"
    s2 = read(f2, "summary.csv")
    if s2 is not None:
        tp2 = read(f2, "throughput.csv")
        md += ["## 6b. Rerun of the 4-shard part (each throughput point measured 3 times)", "",
               table(side_by_side(s2, tp2, [4])), ""]
        if tp2 is not None:
            t = add_variant(tp2)
            t = t[t.concurrency == t.concurrency.max()].groupby("variant").qps
            md += ["Throughput spread over the 3 measurements: " +
                   "; ".join(f"{v} {g.min():.0f}-{g.max():.0f}" for v, g in t) + " QPS.", ""]
        # Docker vs local throughput ratio per strategy: is the slowdown the same for all?
        ltp = read(RES / "exp2_network_delay", "throughput.csv")
        if tp2 is not None and ltp is not None:
            lt = add_variant(ltp)
            lt = lt[(lt.delay_ms == 0) & (lt.jitter_ms == 0) & (lt.N == 4) & (lt.concurrency == lt.concurrency.max())]
            lq = lt.groupby("variant").qps.median()
            dt = add_variant(tp2)
            dq = dt[dt.concurrency == dt.concurrency.max()].groupby("variant").qps.median()
            ratios = {v: dq[v] / lq[v] for v in dq.index if v in lq.index}
            if ratios:
                md += ["**Docker throughput as a share of local:** " +
                       "; ".join(f"{v} {r:.0%}" for v, r in ratios.items()) +
                       ". At 4 shards the slowdown is similar for every strategy (hash, which asks every "
                       "shard, loses a little more), so the order of the strategies is the same in "
                       "containers. This was checked at 4 shards only.", ""]
        spread = (add_variant(s2).groupby("variant").p99_ms
                  .agg(lambda x: f"{x.min():.1f}-{x.max():.1f}"))
        md += ["**p99 per repeat (min-max) in Docker:** " +
               "; ".join(f"{v} {r} ms" for v, r in spread.items()) +
               ". Tail latency in Docker on this laptop is noisy for every strategy (Docker runs "
               "inside WSL, sharing 4 cores with Windows), so compare medians (p50) and throughput "
               "rather than single p99 values.", ""]
    md += ["What to read from it: the strategies keep the same order and the same recall in "
           "containers. Absolute times differ because the setups differ (Linux containers, one pinned "
           "core per shard, PostgreSQL 18, a container network, Docker running inside WSL). The "
           "containers share one laptop, so this does not show what separate machines would do.", ""]
    return "\n".join(md)



# --------------------------------------------------------------------- exp 8
def exp8() -> str | None:
    """Fair comparison: equal recall, with confidence intervals. Also re-reads the
    earlier laptop experiment through the same lens."""
    f = RES / "exp8_fair_comparison"
    f.mkdir(parents=True, exist_ok=True)
    intro = [
        "**Question.** Earlier results compared strategies at *different* quality: hash found 99% of "
        "the true neighbours, cluster p=1 about 67%. Which strategy is really faster when both must "
        "reach the same recall? And can storing border vectors twice (boundary replication) fix "
        "cluster's low recall at p=1?",
        "",
        "**Three fixes in this experiment.**",
        "1. Hash gets its own speed-vs-quality curve: HNSW efSearch 16, 32, 64, 128 (before: 64 only).",
        "2. Boundary replication: the 10% or 20% of vectors closest to a border between two shards "
        "are also stored on the second shard. Queries are routed exactly as before.",
        "3. 5 repeats of 1,000 queries and 3 repeats of every throughput point, reported with 95% "
        "confidence intervals.",
        "",
        "**Setup.** 100K MS MARCO vectors, FAISS HNSW per shard + PostgreSQL storage, 2/4/8 shards on "
        "the laptop (8 shards share 4 CPU threads, so treat 8 as pessimistic), uniform queries, "
        "throughput at 1/4/16 client threads (the table uses 16). Cluster: p = 1..4 at efSearch 64.",
        "",
        "**Analysis version 3 (22 Oct).** The numbers below were recomputed with the corrected "
        "method (see the note below and PROJECT_LOG section 17). The measurements themselves are "
        "unchanged. Known limits of this experiment, fixed in Experiment 9: all hash runs happened "
        "before all cluster runs, one k-means layout only, cluster only at efSearch 64 and p <= 4. "
        "Because of the first one, no significance test between the strategies is made here; treat "
        "these results as preliminary and use Experiment 9.",
    ]
    md = T.report(f, "Experiment 8: fair comparison at equal recall", intro, "exp8_recall_vs_qps.png",
                  no_test_reason="every hash run happened before every cluster run, so timing "
                                 "drift cannot be told apart from a strategy difference (see Experiment 9)") \
        if (f / "summary.csv").exists() else None
    earlier = []
    for name, label in (("exp3_eight_shards", "laptop, Experiment 3 (3 repeats)"),):
        df = T.load(RES / name)
        if df is None or "qps" not in df:
            continue
        earlier += [f"### {label}", "", T.md_table(T.exact_recall_table(df)), ""]
        earlier += T.findings(df, no_test_reason="hash was measured at one setting only and the runs "
                                                  "were not interleaved") + [""]
        earlier += [f"![{label}]({T.plot(df, f, f'exp8_earlier_{name}.png', label)})", ""]
    if earlier:
        block = ["## The same equal-recall view on the earlier runs", "",
                 "Hash has a single setting here (efSearch 64), so its row is one point, and its value at "
        "any lower target is only a lower bound.", ""] + earlier
        md = (md or "# Experiment 8: fair comparison at equal recall\n\n" + "\n".join(intro) +
              "\n\n_Experiment 8 has not been run yet; the section below uses earlier data._\n") \
            + "\n" + "\n".join(block)
    return md


# --------------------------------------------------------------------- exp 9
def exp9() -> str | None:
    """The careful rerun of Experiment 8: interleaved run order, 3 k-means layouts,
    cluster with its own efSearch sweep and p up to N."""
    f = RES / "exp9_fair_rerun"
    if not (f / "summary.csv").exists():
        return None
    intro = [
        "**Question.** The same as Experiment 8 - at the SAME recall, is clustering faster than "
        "hash? - measured more carefully, so the answer is reliable.",
        "",
        "**What is different from Experiment 8.**",
        "1. Run order: 3 rounds; inside each round the six blocks (hash / cluster on 2, 4, 8 "
        "shards) run in a random order, so a slowdown of the laptop cannot favour one strategy.",
        "2. Layout variation: each round trains k-means with a different seed (42, 43, 44), so the "
        "intervals include the difference between equally valid layouts.",
        "3. Cluster gets its own speed knob: efSearch 16 and 64 (hash: 16, 32, 64, 128).",
        "4. Cluster may ask up to all N shards (p = 1..N), so \"not reached\" is a real result.",
        "5. Boundary replication 0% and 20%.",
        "",
        "**Setup.** 100K MS MARCO vectors, FAISS HNSW per shard + PostgreSQL storage, 2/4/8 shards on "
        "the laptop (8 shards share 4 CPU threads), uniform queries. Per setting: 6 latency runs of "
        "1,000 queries (2 per round) and 3 throughput measurements at 16 clients (1 per round).",
    ]
    return T.report(f, "Experiment 9: careful rerun of the fair comparison", intro,
                    "exp9_recall_vs_qps.png", round_size=2)


def main() -> None:
    """Build every experiment's report; one failing experiment must not stop the others.

    Writes results/<exp>/RESULTS.md (exp1: results/exp1_RESULTS.md) and the
    combined results/EXPERIMENTS.md, with image links rewritten to work from results/."""
    parts = []
    for name, fn in (("exp1", exp1), ("exp2_network_delay", exp2), ("exp3_eight_shards", exp3),
                     ("exp4_adaptive_probing", exp4), ("exp5_recluster", exp5), ("exp6_docker", exp6),
                     ("exp8_fair_comparison", exp8),
                     ("exp9_fair_rerun", exp9)):
        try:
            md = fn()
        except Exception as e:  # noqa: BLE001 - one broken experiment must not hide the others
            md = f"# {name}\n\nReport failed: {e}\n"
        if md is None:
            continue
        folder = RES / name if name != "exp1" else RES
        if name != "exp1":
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "RESULTS.md").write_text(md, encoding="utf-8")
        else:
            (RES / "exp1_RESULTS.md").write_text(md, encoding="utf-8")
        # In the combined report, image links are relative to results/.
        parts.append(md.replace("](plots/", f"]({name}/plots/"))
        print("reported", name)
    head = ["# Follow-up experiments", "",
            "Each experiment has its own folder under results/ (exp1_... to exp9_...), its own "
            "plots (file names start with the experiment number) and its own RESULTS.md.", ""]
    (RES / "EXPERIMENTS.md").write_text("\n".join(head) + "\n" + "\n\n".join(parts), encoding="utf-8")
    print("wrote", RES / "EXPERIMENTS.md")


if __name__ == "__main__":
    main()
