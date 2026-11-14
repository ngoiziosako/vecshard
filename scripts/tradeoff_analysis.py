"""Fair comparison of partitioning strategies at equal recall, with honest uncertainty.

    python scripts/tradeoff_analysis.py exp8_fair_comparison      # one results folder
    python scripts/tradeoff_analysis.py exp9_fair_rerun --round-size 2
    python scripts/tradeoff_analysis.py exp10_fair_rerun --round-size 2 --primary hull
    (also called by scripts/report_experiments.py)

Why: "cluster p=1 is 3x faster than hash" compares a strategy finding 67% of the
true neighbours with one finding 99%. The fair question is: to reach the SAME
recall, which strategy is faster?

Every measured configuration is one point (recall, throughput):
  hash            knob = HNSW efSearch (how hard each shard searches)
  cluster         knob = p (how many shards a query asks), plus efSearch if it was swept
  cluster+rep X%  the same, with X% of border vectors stored twice
  adaptive        knob = margin

Method (version 3, 22 Oct 2026; PROJECT_LOG section 17 lists what changed and why):
  1. Throughput may not rise when a query does more work. Measured QPS is noisy, so
     before comparing, each family's QPS is made non-increasing in efSearch and in p
     (isotonic regression, "qps_m"). Raw values are still shown in the tables.
  2. Each family's best curve is its Pareto frontier (settings no other setting beats
     on both recall and QPS). QPS at EXACTLY a target recall is read off that curve by
     linear interpolation of the time per query (1/QPS): running a share of queries
     at one setting and the rest at the next costs time linearly, not QPS.
     If even the cheapest tested setting is above the target, its QPS is only a lower
     bound ("at least").
  3. Uncertainty.
       Without rounds (e.g. Exp 8): recall = mean over DISTINCT queries (each query
       averaged over the runs it appeared in), 95% bootstrap interval; latency and QPS
       = t-interval over repeated runs. No significance test between strategies is
       made when the design does not allow one (Exp 8: all hash runs came first).
       With rounds (Exp 9: each round = a fresh k-means layout, both strategies
       measured in random order): the round is the unit. Recall interval adds the
       between-round (layout) variance to the bootstrap variance; latency and QPS use
       the round means. Strategies are compared ROUND BY ROUND: each round gives one
       exact-target ratio clustered/hash; we report the ratios, their geometric mean
       and a paired t-test on log ratios. Only the PRIMARY comparisons (plain cluster vs
       hash at recall 0.95 and 0.97, fixed in advance) are Holm-corrected and can be called
       "clearly" different; the rest is exploratory (uncorrected p-values).
       "Clearly faster" = corrected p < 0.05 AND every round agrees.
  4. A completeness check lists configurations that miss a round.
  5. Sensitivity checks (added 13 Nov 2026 after the review of 23 Oct; they do not
     change steps 1-4 or any reported number). With rounds, sensitivity() repeats the
     round-by-round comparison (a) as reported, (b) on the convex hull of time per
     query against recall, (c) with the settings chosen on one latency run and
     measured on the other, and gives each a 95% interval of the geometric mean.

Version history: v1 pooled every query of every repeat (intervals ~2x too narrow) and
called a winner when 95% intervals did not overlap; v2 fixed the pooling and used
Welch's test on the fastest measured settings, which still compared unequal recall
and interpolated linearly in QPS (favouring cluster). v3 is described above.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

try:                                  # scipy comes with scikit-learn
    from scipy import stats as _st
except ImportError:                   # pragma: no cover - fallback keeps the script usable
    _st = None

ROOT = Path(__file__).resolve().parent.parent
TARGETS = (0.80, 0.90, 0.95, 0.99)
TEST_TARGETS = (0.90, 0.95, 0.97)     # targets compared in findings()
# The PRIMARY comparisons, fixed before Experiment 9's results were seen: plain cluster vs
# hash at recall 0.95 and 0.97 (where both strategies have real measurements). Only these
# are Holm-corrected and can be called "clearly" faster/slower; everything else
# (replication, 0.90) is reported as exploratory with uncorrected p-values.
PRIMARY_FAMILY, PRIMARY_TARGETS = "cluster", (0.95, 0.97)
T95 = {2: 12.706, 3: 4.303, 4: 3.182, 5: 2.776, 6: 2.571, 7: 2.447, 8: 2.365, 9: 2.306, 10: 2.262}
# Fixed colours/markers for the usual families; any other replication share gets a spare one.
COLORS = {"hash": "#2a78d6", "cluster": "#eb6834", "cluster+rep10%": "#1baf7a",
          "cluster+rep20%": "#8a5cd6", "adaptive": "#c9a227"}
MARKERS = {"hash": "o", "cluster": "s", "cluster+rep10%": "^", "cluster+rep20%": "D", "adaptive": "v"}
SPARE = [("#d6457a", "P"), ("#5a6b7b", "X"), ("#2fa3b5", "h"), ("#9c6b30", "*")]
MUTED = "#777777"


# ------------------------------------------------------------------ small statistics
def t_value(n: int) -> float:
    """Two-sided 95% t critical value for a mean of n values (df = n - 1)."""
    if _st is not None:
        return float(_st.t.ppf(0.975, n - 1))
    return T95.get(n, 1.96)


def t_ci(x) -> tuple[float, float, float]:
    """(mean, lower, upper) of a 95% t-interval for the mean of `x`; NaNs are ignored.

    Used for latency and QPS, where each value is one whole run (or one round), so
    there are only a handful of values: the t-distribution widens the interval to
    account for that. With fewer than 2 values the bounds are NaN (no noise
    estimate); empty input gives three NaNs. The lower bound is clipped at 0 because
    times and rates cannot be negative; a bound of exactly 0 means the runs varied a lot."""
    x = np.asarray(x, dtype=float)
    x = x[~np.isnan(x)]
    if len(x) == 0:
        return np.nan, np.nan, np.nan
    m = float(x.mean())
    if len(x) < 2:
        return m, np.nan, np.nan
    h = t_value(len(x)) * float(x.std(ddof=1)) / np.sqrt(len(x))
    return m, max(0.0, m - h), m + h


def boot_mean_ci(x, n_boot: int = 2000, seed: int = 0) -> tuple[float, float, float]:
    """(mean, lower, upper) of a 95% percentile-bootstrap interval for the mean of `x`.

    `x` must hold ONE value per independent unit (here: one per distinct query),
    otherwise the interval comes out too narrow. Fixed seed: reproducible."""
    x = np.asarray(x, dtype=float)
    rng = np.random.default_rng(seed)
    means = x[rng.integers(0, len(x), (n_boot, len(x)))].mean(axis=1)
    return float(x.mean()), float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def boot_se(x, n_boot: int = 2000, seed: int = 0) -> float:
    """Bootstrap standard error of the mean of `x` (one value per independent unit)."""
    x = np.asarray(x, dtype=float)
    if len(x) < 2:
        return 0.0
    rng = np.random.default_rng(seed)
    return float(x[rng.integers(0, len(x), (n_boot, len(x)))].mean(axis=1).std(ddof=1))


def welch_p(a, b) -> float:
    """Two-sided p-value of Welch's t-test (unequal variances) for mean(a) != mean(b).

    NaN when either side has fewer than 2 values or both have zero spread."""
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    a, b = a[~np.isnan(a)], b[~np.isnan(b)]
    if len(a) < 2 or len(b) < 2 or _st is None:
        return np.nan
    if a.std(ddof=1) == 0 and b.std(ddof=1) == 0:
        return np.nan
    return float(_st.ttest_ind(a, b, equal_var=False).pvalue)


def paired_log_p(ratios, alternative: str = "two-sided") -> float:
    """p-value that the geometric mean of `ratios` is 1 (paired t-test on log ratios).

    alternative "less" tests "ratio < 1" only, "greater" tests "ratio > 1" only (used
    when one side is a bound, so only one direction can be concluded)."""
    lr = np.log(np.asarray(ratios, dtype=float))
    if len(lr) < 2 or _st is None:
        return np.nan
    if lr.std(ddof=1) == 0:                       # identical ratios: no noise to test against
        m = lr.mean()
        hit = (m != 0) if alternative == "two-sided" else (m < 0 if alternative == "less" else m > 0)
        return 0.0 if hit else 1.0
    return float(_st.ttest_1samp(lr, 0.0, alternative=alternative).pvalue)


def holm(pvals) -> np.ndarray:
    """Holm-Bonferroni adjusted p-values (NaNs stay NaN and don't count as tests)."""
    p = np.asarray(pvals, dtype=float)
    out = np.full_like(p, np.nan)
    idx = np.where(~np.isnan(p))[0]
    m = len(idx)
    if m == 0:
        return out
    order = idx[np.argsort(p[idx])]
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * p[i]))
        out[i] = running
    return out


def pav_decreasing(y) -> np.ndarray:
    """Isotonic regression: the closest non-increasing sequence to `y` (pool adjacent
    violators, equal weights). NaNs are left in place and skipped."""
    y = np.asarray(y, dtype=float)
    out = y.copy()
    ok = np.where(~np.isnan(y))[0]
    blocks = []                                   # [sum, count]
    for v in y[ok]:
        blocks.append([v, 1])
        while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] < blocks[-1][0] / blocks[-1][1]:
            s, c = blocks.pop()
            blocks[-1][0] += s
            blocks[-1][1] += c
    vals = np.concatenate([[s / c] * c for s, c in blocks]) if blocks else np.array([])
    out[ok] = vals
    return out


# ------------------------------------------------------------------ labels and families
def family(r) -> str:
    """Strategy family of a summary row: "hash", "adaptive", "cluster" or "cluster+rep10%" etc."""
    if r.strategy == "hash":
        return "hash"
    if r.strategy == "adaptive":
        return "adaptive"
    rep = float(r.get("replicate", 0) or 0)
    return f"cluster+rep{rep * 100:g}%" if rep > 0 else "cluster"


def family_order(families) -> list[str]:
    """Display order: hash, cluster, cluster+rep (by share), adaptive."""
    fams = set(families)

    def share(f):
        return float(f[len("cluster+rep"):-1]) if f.startswith("cluster+rep") else 0.0
    reps = sorted((f for f in fams if f.startswith("cluster+rep")), key=share)
    return ([f for f in ("hash", "cluster") if f in fams] + reps +
            [f for f in ("adaptive",) if f in fams])


def style(fam: str, families=()) -> tuple[str, str]:
    """(colour, marker) for a family. Families without a fixed style get the spare
    styles in display order among the other unknown families in `families`, so
    different families in one chart never share a look (up to len(SPARE) of them)."""
    if fam in COLORS:
        return COLORS[fam], MARKERS[fam]
    unknown = [f for f in family_order(set(families) | {fam}) if f not in COLORS]
    return SPARE[unknown.index(fam) % len(SPARE)]


def knob(r, sweeps: dict) -> str:
    """The setting that moves a family along its recall-vs-speed curve, as a short label.

    hash: "ef=32" when efSearch was swept, else "all N"; cluster: "p=2", or
    "p=2 ef=16" when that family was measured at several efSearch values;
    adaptive: "m=0.05". `sweeps` maps family -> True if its efSearch varied."""
    swept = sweeps.get(r.family, False)
    if r.family == "hash":
        return f"ef={int(r.ef_search)}" if swept else f"all {int(r.N)}"
    if r.family == "adaptive":
        return f"m={r.margin:g}" + (f" ef={int(r.ef_search)}" if swept else "")
    return f"p={int(r.p)}" + (f" ef={int(r.ef_search)}" if swept else "")


def _strategy_of(fam: str) -> str:
    return "hash" if fam == "hash" else "adaptive" if fam == "adaptive" else "cluster"


# Columns that identify one configuration ("one point on the recall-vs-QPS plot").
CONFIG_KEYS = ["N", "size", "family", "p", "ef_search", "replicate", "margin"]


# ------------------------------------------------------------------ reading a results folder
def _per_query(folder: Path, g: pd.DataFrame) -> pd.DataFrame | None:
    """Per-query recall rows (round, query, recall) of the runs in `g`, or None when
    the runs/ files are missing. Files without a query column get one id per row."""
    parts = []
    for r in g.itertuples():
        f = folder / "runs" / f"{r.run}.csv"
        if f.exists():
            q = pd.read_csv(f)
            if "query" not in q:
                q["query"] = np.arange(len(q)) + 10_000_000 * len(parts)   # no ids: all distinct
            q["round"] = getattr(r, "round", 0)
            parts.append(q[["round", "query", "recall"]])
    return pd.concat(parts) if parts else None


def _per_query_recall(folder: Path, g: pd.DataFrame) -> np.ndarray:
    """One recall value per DISTINCT query for the runs of group `g` (averaged over the
    runs it appeared in). Falls back to the per-run averages in summary.csv when the
    per-query files in runs/ are missing."""
    q = _per_query(folder, g)
    if q is None:
        return g.recall_at_k.to_numpy()
    return q.groupby("query").recall.mean().to_numpy()


def _match_throughput(tp: pd.DataFrame, key: dict, workload: str) -> pd.DataFrame:
    """Rows of throughput.csv measured with the same configuration as `key` (no network delay)."""
    t = tp[(tp.N == key["N"]) & (tp["size"] == key["size"]) & (tp.workload == workload) &
           (tp.delay_ms == 0) & (tp.jitter_ms == 0) & (tp.p == key["p"]) &
           (tp.ef_search == key["ef_search"]) & (tp.replicate == key["replicate"])]
    t = t[t.strategy == _strategy_of(key["family"])]
    if key["family"] == "adaptive":
        t = t[np.isclose(t.margin, key["margin"])]
    return t


def _match_build(build: pd.DataFrame | None, key: dict) -> float:
    """Stored copies per vector (1.0 = no replication) for the configuration `key`,
    matched on N, corpus size, strategy and replication share. Older folders without
    that column: 1 + share."""
    if build is not None and "stored_copies" in build:
        rep = build["replicate"] if "replicate" in build else 0.0
        b = build[(build.N == key["N"]) & (build["size"] == key["size"]) &
                  (build.strategy == _strategy_of(key["family"])) & (rep == key["replicate"])]
        return float(b.stored_copies.mean()) if len(b) else 1.0 + float(key["replicate"] or 0)
    return 1.0 + float(key["replicate"] or 0)


def _join(vals) -> str:
    return ";".join("" if np.isnan(v) else f"{v:.6g}" for v in vals)


def _split(s) -> np.ndarray:
    if not isinstance(s, str) or not s:
        return np.array([])
    return np.array([float(v) if v else np.nan for v in s.split(";")])


def load(folder: Path, workload: str = "uniform", round_size: int | None = None) -> pd.DataFrame | None:
    """One row per configuration with point estimates and 95% intervals.

    Reads summary.csv, throughput.csv, build.csv and runs/*.csv from `folder`, keeps
    only `workload` runs without simulated network delay, and groups the repeats of
    each configuration (CONFIG_KEYS). `round_size` = latency repeats per round (Exp 9:
    2); the round of a run is rep // round_size and of a throughput value tp_rep //
    round_size. Without it every repeat is treated as an independent run.

    Extra columns: qps_runs (the QPS values used, ";"-joined), and in round mode
    round_ids / recall_by_round / qps_by_round (per-round values, same order)."""
    sp, tp_path = folder / "summary.csv", folder / "throughput.csv"
    if not sp.exists():
        return None
    s = pd.read_csv(sp)
    tp = pd.read_csv(tp_path) if tp_path.exists() else None
    for df in (s, tp):
        if df is None:
            continue
        # Older result folders predate some columns: fill in what those runs used.
        for c, v in (("ef_search", 64), ("replicate", 0.0), ("delay_ms", 0.0), ("jitter_ms", 0.0),
                     ("margin", np.nan), ("workload", "uniform")):
            if c not in df:
                df[c] = v
        df["replicate"] = df["replicate"].fillna(0.0)
    s = s[(s.workload == workload) & (s.delay_ms == 0) & (s.jitter_ms == 0)].copy()
    if s.empty:
        return None
    rounds = round_size is not None
    s["round"] = s.rep // round_size if rounds else 0
    if tp is not None:
        tp["round"] = tp.tp_rep // round_size if rounds else 0
    s["family"] = s.apply(family, axis=1)
    sweeps = {f: g.ef_search.nunique() > 1 for f, g in s.groupby("family")}
    build = pd.read_csv(folder / "build.csv") if (folder / "build.csv").exists() else None

    rows = []
    for values, g in s.groupby(CONFIG_KEYS, dropna=False):
        key = dict(zip(CONFIG_KEYS, values))
        rec = dict(key)
        q = _per_query(folder, g)
        if q is None:                                   # no per-query files: per-run values
            q = pd.DataFrame({"round": g["round"].to_numpy(), "query": np.arange(len(g)),
                              "recall": g.recall_at_k.to_numpy()})
        per_query = q.groupby("query").recall.mean().to_numpy()
        rids = sorted(g["round"].unique())
        if rounds and len(rids) > 1:
            # Round = a different k-means layout: add its variance to the query bootstrap.
            r_means = np.array([q[q["round"] == r].groupby("query").recall.mean().mean() for r in rids])
            m = float(r_means.mean())
            se = np.sqrt(boot_se(per_query) ** 2 + r_means.var(ddof=1) / len(rids))
            rec["recall"], rec["recall_lo"], rec["recall_hi"] = m, m - 1.96 * se, m + 1.96 * se
            rec["p50"], rec["p50_lo"], rec["p50_hi"] = t_ci(g.groupby("round").p50_ms.mean())
            rec["p99"], rec["p99_lo"], rec["p99_hi"] = t_ci(g.groupby("round").p99_ms.mean())
        else:
            r_means = np.array([float(per_query.mean())])
            rec["recall"], rec["recall_lo"], rec["recall_hi"] = boot_mean_ci(per_query)
            rec["p50"], rec["p50_lo"], rec["p50_hi"] = t_ci(g.p50_ms)
            rec["p99"], rec["p99_lo"], rec["p99_hi"] = t_ci(g.p99_ms)
        rec["shards"] = float(g.nodes_mean.mean())
        rec["repeats"] = len(g)
        rec["rounds"] = len(rids)
        rec["queries"] = len(per_query)                 # distinct queries
        if tp is not None:
            t = _match_throughput(tp, key, workload)   # QPS at the highest client count
            c = t.concurrency.max() if len(t) else np.nan
            t = t[t.concurrency == c]
            rec["conc"] = c
            if rounds:
                by_round = t.groupby("round").qps.mean()
                vals = by_round.to_numpy()
                rec["qps_by_round"] = _join([by_round.get(r, np.nan) for r in rids])
            else:
                vals = t.qps.to_numpy()
            rec["qps"], rec["qps_lo"], rec["qps_hi"] = t_ci(vals)
            rec["qps_runs"] = _join(vals)
        if rounds:
            rec["round_ids"] = ";".join(str(int(r)) for r in rids)
            rec["recall_by_round"] = _join(r_means)
        rec["stored_copies"] = _match_build(build, key)
        rows.append(rec)
    out = pd.DataFrame(rows)
    out["setting"] = out.apply(lambda r: knob(r, sweeps), axis=1)
    if "qps" in out:
        out["qps_m"] = monotone_qps(out)
    return out.sort_values(["N", "family", "recall"]).reset_index(drop=True)


def _qps_values(r) -> np.ndarray:
    v = _split(getattr(r, "qps_runs", ""))
    return v if len(v) else np.array([r.qps])


# ------------------------------------------------------------------ curves and interpolation
def monotone_qps(df: pd.DataFrame, col: str = "qps") -> pd.Series:
    """QPS made non-increasing in efSearch and in p for each family (isotonic regression).

    Doing more work per query (higher efSearch, more shards asked) cannot make a
    strategy serve more queries per second; measured values that say otherwise are
    noise. hash: along efSearch. cluster families: along p at each efSearch, then
    along efSearch at each p, then along p again. Adaptive is left as measured."""
    q = df[col].astype(float).copy()
    keys = ["N", "size", "family"]
    for _, g in df[df.family == "hash"].groupby(keys):
        idx = g.sort_values("ef_search").index
        q[idx] = pav_decreasing(q[idx].to_numpy())
    cl = df[df.family.str.startswith("cluster")]
    for along, fixed in (("p", "ef_search"), ("ef_search", "p"), ("p", "ef_search")):
        for _, g in cl.groupby(keys + [fixed]):
            idx = g.sort_values(along).index
            q[idx] = pav_decreasing(q[idx].to_numpy())
    return q


def frontier(points: pd.DataFrame, col: str | None = None) -> pd.DataFrame:
    """The settings no other setting beats on BOTH recall and QPS (the Pareto frontier),
    sorted by recall: a family's best achievable recall-vs-speed curve. Uses the
    smoothed QPS (qps_m) when present. Rows without a QPS value are ignored."""
    col = col or ("qps_m" if "qps_m" in points else "qps")
    pts = points[points[col].notna()]
    p = pts.sort_values(["recall", col], ascending=[False, False])
    keep, best = [], -np.inf
    for i, r in p.iterrows():
        if r[col] >= best:        # ties stay: after smoothing a flat stretch is a real part of the curve
            keep.append(i)
            best = r[col]
    return pts.loc[keep].sort_values("recall")


def lower_hull(points: pd.DataFrame, col: str | None = None) -> pd.DataFrame:
    """The frontier settings that lie on the lower convex hull of time per query
    (1/QPS) against recall, sorted by recall.

    Interpolating time between two settings means "run a share of the queries at one
    and the rest at the other". If that is allowed between neighbours it is allowed
    between ANY two settings, so the consistent best curve is the convex hull: a
    frontier setting that lies above the straight line joining two others is beaten
    by mixing those two, and is dropped here."""
    col = col or ("qps_m" if "qps_m" in points else "qps")
    fr = frontier(points, col)
    x, y = fr.recall.to_numpy(float), 1.0 / fr[col].to_numpy(float)
    keep: list[int] = []
    for i in range(len(fr)):
        if keep and np.isclose(x[i], x[keep[-1]]):       # same recall: keep the faster one
            if y[i] < y[keep[-1]]:
                keep[-1] = i
            continue
        while len(keep) >= 2:
            a, b = keep[-2], keep[-1]
            if (x[b] - x[a]) * (y[i] - y[a]) - (y[b] - y[a]) * (x[i] - x[a]) <= 1e-18:
                keep.pop()                               # b lies on or above the line a -> i
            else:
                break
        keep.append(i)
    return fr.iloc[keep]


def qps_at_recall(points: pd.DataFrame, target: float, col: str | None = None,
                  hull: bool = False) -> tuple[float, str]:
    """Throughput this family would have at EXACTLY `target` recall.

    Interpolates the time per query (1/QPS) linearly between the two frontier
    settings either side of the target (with hull=True: between the two settings on
    the convex hull, see lower_hull). Returns (qps, kind): "interp" (exact or
    interpolated), "at least" (even the cheapest tested setting is above the target,
    so its QPS is a lower bound), "not reached", or "no data" (no QPS measured)."""
    col = col or ("qps_m" if "qps_m" in points else "qps")
    if points.empty or points[col].notna().sum() == 0:
        return np.nan, "no data"
    fr = lower_hull(points, col) if hull else frontier(points, col)
    if fr.recall.max() < target:
        return np.nan, "not reached"
    exact = fr[np.isclose(fr.recall, target)]
    if len(exact):
        return float(exact[col].max()), "interp"
    if fr.recall.min() > target:
        return float(fr[col].max()), "at least"
    hi = fr[fr.recall >= target].iloc[0]
    lo = fr[fr.recall < target].iloc[-1]
    w = (target - lo.recall) / (hi.recall - lo.recall)
    t = (1.0 - w) / lo[col] + w / hi[col]            # seconds per query, interpolated
    return float(1.0 / t), "interp"


def _ratio_cell(q, k, hq, hk) -> str:
    """Ratio text with a bound marker: hash only a lower bound -> ratio is an upper
    bound ("<="); this family only a lower bound -> ">="; both -> unknown ("?")."""
    ratio = q / hq
    if k == "at least" and hk == "at least":
        return "?x hash, both are lower bounds"
    sign = "<= " if hk == "at least" else ">= " if k == "at least" else ""
    return f"{sign}{ratio:.2f}x hash"


# ------------------------------------------------------------------ tables
def equal_recall(df: pd.DataFrame, targets=TARGETS) -> pd.DataFrame:
    """DESCRIPTIVE: for each N and target, the fastest MEASURED setting of each family
    whose average recall reaches the target, with the recall it actually achieved.
    Hash is often above the target here, so use exact_recall_table() to compare."""
    rows = []
    for (n, size), g in df.groupby(["N", "size"]):
        for tgt in targets:
            row = {"N": int(n), "target": f">= {tgt:.2f}"}
            hash_q = np.nan
            for fam in family_order(g.family):
                ok = g[(g.family == fam) & (g.recall >= tgt) & g.qps.notna()]
                if ok.empty:
                    row[fam] = "not reached"
                    continue
                best = ok.loc[ok.qps.idxmax()]
                row[fam] = f"{best.setting}: {best.qps:,.0f} QPS (recall {best.recall:.3f})"
                if fam == "hash":
                    hash_q = best.qps
                elif not np.isnan(hash_q):
                    row[fam] += f", {best.qps / hash_q:.2f}x hash"
            rows.append(row)
    return pd.DataFrame(rows)


def exact_recall_table(df: pd.DataFrame, targets=TARGETS, hull: bool = False) -> pd.DataFrame:
    """For each N and target: each family's QPS at exactly the target (smoothed curve,
    1/QPS interpolation; on the convex hull with hull=True) and the ratio to hash,
    with bound markers."""
    rows = []
    for (n, size), g in df.groupby(["N", "size"]):
        for tgt in targets:
            row = {"N": int(n), "target": f"{tgt:.2f}"}
            hq, hk = qps_at_recall(g[g.family == "hash"], tgt, hull=hull) if (g.family == "hash").any() \
                else (np.nan, "no data")
            for fam in family_order(g.family):
                q, k = qps_at_recall(g[g.family == fam], tgt, hull=hull)
                if k in ("not reached", "no data"):
                    row[fam] = k
                    continue
                cell = (">= " if k == "at least" else "") + f"{q:,.0f}"
                if fam != "hash" and hk not in ("not reached", "no data"):
                    cell += f" ({_ratio_cell(q, k, hq, hk)})"
                row[fam] = cell
            rows.append(row)
    return pd.DataFrame(rows)


def ci_table(df: pd.DataFrame) -> pd.DataFrame:
    """Every configuration as a display table, "mean [lower, upper]" per cell.

    Intervals are left out when there was only one run (no noise estimate)."""
    def fmt(m, lo, hi, d=3, scale=1.0):
        if np.isnan(m):
            return ""
        if np.isnan(lo):
            return f"{m * scale:.{d}f}"
        return f"{m * scale:.{d}f} [{lo * scale:.{d}f}, {hi * scale:.{d}f}]"
    order = {f: i for i, f in enumerate(family_order(df.family))}
    d = df.assign(_o=df.family.map(order)).sort_values(["N", "_o", "recall"])
    cols = {
        "N": d.N.astype(int), "family": d.family, "setting": d.setting,
        "recall@10 [95% CI]": [fmt(r.recall, r.recall_lo, r.recall_hi) for r in d.itertuples()],
        "p50 ms [95% CI]": [fmt(r.p50, r.p50_lo, r.p50_hi, 2) for r in d.itertuples()],
        "p99 ms [95% CI]": [fmt(r.p99, r.p99_lo, r.p99_hi, 2) for r in d.itertuples()],
        "QPS [95% CI]": [fmt(r.qps, r.qps_lo, r.qps_hi, 0) if "qps" in d else "" for r in d.itertuples()],
        "shards asked": d.shards.round(2),
        "stored copies": d.stored_copies.round(2),
        "runs": d.repeats,
    }
    if "round_ids" in d:
        cols["rounds"] = d.rounds
    cols["queries"] = d.queries
    return pd.DataFrame(cols)


def md_table(df: pd.DataFrame) -> str:
    """A DataFrame as a GitHub markdown table; missing values become empty cells."""
    cols = list(df.columns)
    lines = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        lines.append("| " + " | ".join("" if pd.isna(r[c]) else str(r[c]) for c in cols) + " |")
    return "\n".join(lines)


# ------------------------------------------------------------------ per-round comparison
def round_points(df: pd.DataFrame) -> pd.DataFrame:
    """Long table: one row per (configuration, round) with that round's recall and QPS,
    QPS smoothed per round. Empty when the folder has no rounds."""
    if "round_ids" not in df:
        return pd.DataFrame()
    rows = []
    for r in df.itertuples():
        ids = [int(x) for x in str(r.round_ids).split(";") if x != ""]
        rec = _split(r.recall_by_round)
        qps = _split(getattr(r, "qps_by_round", ""))
        for i, rid in enumerate(ids):
            rows.append({"N": r.N, "size": r.size, "family": r.family, "p": r.p,
                         "ef_search": r.ef_search, "replicate": r.replicate, "setting": r.setting,
                         "round": rid, "recall": rec[i] if i < len(rec) else np.nan,
                         "qps": qps[i] if i < len(qps) else np.nan})
    long = pd.DataFrame(rows)
    long["qps_m"] = np.nan
    for _, g in long.groupby("round"):
        long.loc[g.index, "qps_m"] = monotone_qps(g.reset_index(drop=True)).to_numpy()
    return long


def paired_tests(df: pd.DataFrame, targets=TEST_TARGETS, hull: bool = False) -> pd.DataFrame:
    """Round-by-round comparison of every clustered family with hash at each target.

    hull=False reads each curve between neighbouring frontier settings (Experiments 8
    and 9, as reported); hull=True reads it off the convex hull (the primary analysis
    fixed for Experiment 10, see docs/EXP10_ANALYSIS_PLAN.md).

    Each round gives one exact-target ratio (family QPS / hash QPS). Rounds where a
    side only has a lower bound or does not reach the target make the ratio a bound,
    so only a one-sided test (the direction a bound still allows) is made, or none.
    Holm correction is applied to the primary rows only; exploratory rows keep raw p."""
    long = round_points(df)
    rows = []
    if long.empty:
        return pd.DataFrame()
    for (n, size), g in long.groupby(["N", "size"]):
        for tgt in targets:
            for fam in [f for f in family_order(g.family) if f.startswith("cluster")]:
                ratios, notes, hb, fb = [], [], False, False
                for rid, gr in g.groupby("round"):
                    hq, hk = qps_at_recall(gr[gr.family == "hash"], tgt, hull=hull)
                    fq, fk = qps_at_recall(gr[gr.family == fam], tgt, hull=hull)
                    if hk in ("not reached", "no data"):
                        notes.append(f"round {rid}: hash {hk}")
                        continue
                    if fk in ("not reached", "no data"):
                        notes.append(f"round {rid}: {fam} {fk}")
                        continue
                    ratios.append(fq / hq)
                    hb, fb = hb or hk == "at least", fb or fk == "at least"
                # Which conclusion is still valid when a side is only a lower bound?
                #   hash a lower bound -> true ratio is SMALLER -> only "hash faster" (ratio < 1)
                #   family a lower bound -> true ratio is LARGER -> only "cluster faster" (ratio > 1)
                kind = ("none" if hb and fb else "upper" if hb else "lower" if fb else "exact")
                complete = len(ratios) == g["round"].nunique() and not notes and kind != "none"
                alt = {"exact": "two-sided", "upper": "less", "lower": "greater"}.get(kind)
                if kind == "none":
                    notes.append("both sides are lower bounds in some round")
                rows.append({"N": int(n), "target": tgt, "family": fam, "ratios": ratios,
                             "geomean": float(np.exp(np.mean(np.log(ratios)))) if ratios else np.nan,
                             "kind": kind, "p": paired_log_p(ratios, alt) if complete else np.nan,
                             "notes": "; ".join(notes)})
    out = pd.DataFrame(rows)
    if len(out):
        out["primary"] = (out.family == PRIMARY_FAMILY) & out.target.isin(PRIMARY_TARGETS)
        out["p_holm"] = np.nan
        prim = out.primary.to_numpy()
        out.loc[prim, "p_holm"] = holm(out.p.to_numpy()[prim])
        out.loc[~prim, "p_holm"] = out.p[~prim]        # exploratory: uncorrected
    return out


def _fmt_p(p) -> str:
    return "p < 0.001" if p < 0.001 else f"p = {p:.3f}"


def findings(df: pd.DataFrame, tests: pd.DataFrame | None = None,
             no_test_reason: str | None = None, hull: bool = False) -> list[str]:
    """Plain-language observations computed from the numbers (no hand-typed values).

    With round-by-round tests (`tests` from paired_tests) each line gives the
    per-round ratios, their geometric mean and the Holm-corrected paired test.
    Without them the exact-target ratio is given with `no_test_reason`."""
    out = []
    if "qps" not in df:              # no throughput measured: nothing to compare
        return out
    for n, g in df.groupby("N"):
        n = int(n)
        clustered = [f for f in family_order(g.family) if f.startswith("cluster")]
        for tgt in TEST_TARGETS:
            hq, hk = qps_at_recall(g[g.family == "hash"], tgt, hull=hull)
            if hk in ("no data",):
                continue
            parts = []
            for fam in clustered:
                fq, fk = qps_at_recall(g[g.family == fam], tgt, hull=hull)
                if fk == "not reached":
                    top = int(g[g.family == fam].p.max())
                    parts.append(f"{fam} does not reach it (p up to {top})")
                    continue
                if fk == "no data":
                    continue
                if hk == "not reached":
                    parts.append(f"{fam} reaches it ({fq:,.0f} QPS{' or more' if fk == 'at least' else ''})"
                                 " but hash does not")
                    continue
                txt = f"{fam} {_ratio_cell(fq, fk, hq, hk)}"
                if tests is not None and len(tests):
                    t = tests[(tests.N == n) & np.isclose(tests.target, tgt) & (tests.family == fam)]
                    if len(t):
                        t = t.iloc[0]
                        rr = ", ".join(f"{x:.2f}" for x in t.ratios)
                        txt += f" (rounds: {rr}"
                        if np.isnan(t.p_holm):
                            txt += "; no test: " + (t.notes or "fewer than 2 rounds") + ")"
                        else:
                            faster = all(x > 1 for x in t.ratios)
                            slower = all(x < 1 for x in t.ratios)
                            sig = t.p_holm < 0.05
                            win, lose = (("**clearly faster than hash**", "**clearly slower than hash**")
                                         if t.primary else
                                         ("faster than hash (exploratory)", "slower than hash (exploratory)"))
                            if t.kind == "exact":
                                verdict = (win if sig and faster else lose if sig and slower else
                                           "**no clear difference**" if t.primary else "no clear difference")
                                test = "paired test"
                            elif t.kind == "upper":      # only "hash faster" can be shown
                                verdict = (lose if sig and slower else
                                           "not shown to differ (hash is only a lower bound, so only a "
                                           "hash win could be shown)")
                                test = "one-sided paired test"
                            else:                        # family is a lower bound: only a cluster win
                                verdict = (win if sig and faster else
                                           "not shown to differ (this side is only a lower bound)")
                                test = "one-sided paired test"
                            ptxt = (f"Holm-corrected {_fmt_p(t.p_holm)}" if t.primary
                                    else f"uncorrected {_fmt_p(t.p_holm)}")
                            txt += (f"; geometric mean {t.geomean:.2f}x; {test}, {ptxt}) - {verdict}")
                parts.append(txt)
            if not parts:
                continue
            head = f"- **{n} shards, recall exactly {tgt:.2f}:** "
            hdesc = ("hash " + (f"at least {hq:,.0f} QPS (its cheapest setting is already above "
                                "the target)" if hk == "at least" else f"{hq:,.0f} QPS")
                     if hk != "not reached" else "hash does not reach it")
            line = head + hdesc + "; " + "; ".join(parts) + "."
            if (tests is None or not len(tests)) and no_test_reason:
                line += f" No significance test: {no_test_reason}."
            out.append(line)
        base = g[(g.family == "cluster") & (g.p == 1)]
        for fam in [f for f in family_order(g.family) if f.startswith("cluster+rep") and "qps" in g]:
            rp = g[(g.family == fam) & (g.p == 1)]
            common = sorted(set(base.ef_search) & set(rp.ef_search))
            if not common:
                continue
            ef = common[-1]          # compare at the same efSearch (the largest both have)
            b = base[base.ef_search == ef].iloc[0]
            r = rp[rp.ef_search == ef].iloc[0]
            out.append(f"- **{n} shards, p=1, {fam[8:]}:** recall {b.recall:.3f} -> {r.recall:.3f} "
                       f"(+{r.recall - b.recall:.3f}) for {r.stored_copies:.2f}x storage; "
                       f"QPS {b.qps:,.0f} -> {r.qps:,.0f}.")
    return out


def completeness(df: pd.DataFrame) -> list[str]:
    """Configurations that miss a round (only in round mode)."""
    if "round_ids" not in df:
        return []
    want = df.rounds.max()
    miss = df[df.rounds < want]
    return [f"- {r.family} {r.setting} on {int(r.N)} shards has {int(r.rounds)} of {int(want)} rounds"
            for r in miss.itertuples()]


# ------------------------------------------------------------------ sensitivity checks
# Added after the 23 Oct 2026 review (docs/REVIEW_2026-10-23.md, sections 1D and 3). They do
# not replace the reported comparison (paired_tests, fixed before the results were seen);
# they show how much its answer depends on choices the review questioned.
SENS_METHODS = ("reported", "hull", "crossfit")


def log_ratio_ci(ratios) -> tuple[float, float, float]:
    """(geometric mean, lower, upper) of a 95% t-interval for the mean log ratio.

    This is what the rounds can and cannot rule out: an interval from 0.6 to 1.4
    means anything between "40% slower" and "40% faster" is compatible with the data.
    Bounds are NaN with fewer than 2 ratios."""
    r = np.asarray(ratios, dtype=float)
    r = r[~np.isnan(r)]
    if len(r) == 0:
        return np.nan, np.nan, np.nan
    lr = np.log(r)
    gm = float(np.exp(lr.mean()))
    if len(r) < 2:
        return gm, np.nan, np.nan
    h = t_value(len(r)) * float(lr.std(ddof=1)) / np.sqrt(len(r))
    return gm, float(np.exp(lr.mean() - h)), float(np.exp(lr.mean() + h))


def _round_ratios(g: pd.DataFrame, fam: str, tgt: float, hull: bool):
    """Per-round ratio family/hash at the target, as in paired_tests: (ratios, kind, notes)."""
    ratios, notes, hb, fb = [], [], False, False
    for rid, gr in g.groupby("round"):
        hq, hk = qps_at_recall(gr[gr.family == "hash"], tgt, hull=hull)
        fq, fk = qps_at_recall(gr[gr.family == fam], tgt, hull=hull)
        if hk in ("not reached", "no data"):
            notes.append(f"round {rid}: hash {hk}")
        elif fk in ("not reached", "no data"):
            notes.append(f"round {rid}: {fam} {fk}")
        else:
            ratios.append(fq / hq)
            hb, fb = hb or hk == "at least", fb or fk == "at least"
    kind = "none" if hb and fb else "upper" if hb else "lower" if fb else "exact"
    return ratios, kind, notes


def _pick(points: pd.DataFrame, tgt: float, col: str = "qps"):
    """Which setting(s) a family would run to hit `tgt`, chosen on `points` (columns
    recall and `col`; index = setting key): (kind, low setting, high setting, weight of high)."""
    if points.empty:
        return "no data", None, None, 0.0
    fr = lower_hull(points, col)
    if fr.recall.max() < tgt:
        return "not reached", None, None, 0.0
    if fr.recall.min() > tgt:
        i = fr[col].idxmax()
        return "at least", i, i, 0.0
    hi = fr[fr.recall >= tgt].iloc[0]
    below = fr[fr.recall < tgt]
    if np.isclose(hi.recall, tgt) or below.empty:
        return "interp", hi.name, hi.name, 0.0
    lo = below.iloc[-1]
    return "interp", lo.name, hi.name, float((tgt - lo.recall) / (hi.recall - lo.recall))


def crossfit_latency(folder: Path, round_size: int, targets=TEST_TARGETS,
                     workload: str = "uniform") -> pd.DataFrame:
    """Round-by-round ratios where the settings are CHOSEN on one latency run and
    their cost is MEASURED on the other (then the two runs swap roles).

    The reported comparison picks each strategy's best curve from the same noisy
    numbers it then reads the speed from. Picking the best of many noisy values is
    optimistic, and more so for the strategy with more settings to pick from
    (cluster). Here the pick and the measurement use different runs, so that
    optimism cannot enter. The cost is the mean time of a query sent on its own
    (sequential latency), not QPS at 16 clients - throughput was measured only once
    per round, so it cannot be split. ratio = hash time / family time, so above 1
    still means the clustered family is faster.

    One row per (N, target, family) with the per-round ratios (geometric mean of the
    two directions) and the recall the chosen settings actually reached on the
    measuring run. Empty if round_size < 2 or mean_ms is missing."""
    sp = folder / "summary.csv"
    if round_size is None or round_size < 2 or not sp.exists():
        return pd.DataFrame()
    s = pd.read_csv(sp)
    if "mean_ms" not in s:
        return pd.DataFrame()
    for c, v in (("ef_search", 64), ("replicate", 0.0), ("delay_ms", 0.0), ("jitter_ms", 0.0),
                 ("margin", np.nan), ("workload", "uniform")):
        if c not in s:
            s[c] = v
    s["replicate"] = s["replicate"].fillna(0.0)
    s = s[(s.workload == workload) & (s.delay_ms == 0) & (s.jitter_ms == 0)].copy()
    if s.empty:
        return pd.DataFrame()
    s["round"] = s.rep // round_size
    s["half"] = ((s.rep % round_size) >= round_size / 2).astype(int)   # first / second half of a round
    s["family"] = s.apply(family, axis=1)
    key = ["p", "ef_search"]
    pts = (s.groupby(["N", "size", "family", "round", "half"] + key, dropna=False)
            .agg(recall=("recall_at_k", "mean"), ms=("mean_ms", "mean")).reset_index())
    pts["qps"] = 1000.0 / pts.ms
    # As in the reported analysis, the choosing run is first smoothed so that more work
    # (higher efSearch, more shards) is never faster. The measuring run is used raw.
    pts["qps_m"] = np.nan
    for _, gh in pts.groupby(["round", "half"]):
        pts.loc[gh.index, "qps_m"] = monotone_qps(gh.reset_index(drop=True)).to_numpy()
    rows = []
    for (n, size), g in pts.groupby(["N", "size"]):
        fams = [f for f in family_order(g.family) if f.startswith("cluster")]
        for tgt in targets:
            for fam in fams:
                ratios, rec_h, rec_f, notes, hb, fb = [], [], [], [], False, False
                for rid, gr in g.groupby("round"):
                    logs, ok = [], True
                    for sel in (0, 1):
                        est, cost, reached = 1 - sel, {}, {}
                        for name in ("hash", fam):
                            a = gr[(gr.family == name) & (gr.half == sel)].set_index(key)
                            b = gr[(gr.family == name) & (gr.half == est)].set_index(key)
                            a = a[a.index.isin(b.index)]
                            kind, lo, hi, w = _pick(a, tgt, "qps_m")
                            if kind in ("not reached", "no data"):
                                notes.append(f"round {rid}: {name} {kind}")
                                ok = False
                                break
                            cost[name] = (1 - w) * b.loc[lo, "ms"] + w * b.loc[hi, "ms"]
                            reached[name] = (1 - w) * b.loc[lo, "recall"] + w * b.loc[hi, "recall"]
                            if kind == "at least":
                                hb, fb = hb or name == "hash", fb or name == fam
                        if not ok:
                            break
                        logs.append(np.log(cost["hash"] / cost[fam]))
                        rec_h.append(reached["hash"])
                        rec_f.append(reached[fam])
                    if ok:
                        ratios.append(float(np.exp(np.mean(logs))))
                kind = "none" if hb and fb else "upper" if hb else "lower" if fb else "exact"
                rows.append({"N": int(n), "target": tgt, "family": fam, "ratios": ratios, "kind": kind,
                             "hash_recall": float(np.mean(rec_h)) if rec_h else np.nan,
                             "family_recall": float(np.mean(rec_f)) if rec_f else np.nan,
                             "notes": "; ".join(dict.fromkeys(notes))})
    return pd.DataFrame(rows)


def sensitivity(df: pd.DataFrame, folder: Path | None = None, round_size: int | None = None,
                targets=TEST_TARGETS) -> pd.DataFrame:
    """The round-by-round comparison under three analyses, each with a 95% interval.

      reported  the comparison as reported (Pareto frontier, neighbouring settings)
      hull      the same, read off the convex hull of time per query against recall
      crossfit  settings chosen on one latency run, cost measured on the other
                (sequential latency instead of 16-client QPS; needs `folder`)

    Long table: N, target, family, method, ratios, geomean, lo, hi, kind, p, n, notes
    (+ hash_recall / family_recall for crossfit). p is an uncorrected paired t-test on
    the log ratios (one-sided when a side is only a bound), given for comparison only:
    none of these rows is a pre-registered test. Empty without rounds."""
    long = round_points(df)
    if long.empty:
        return pd.DataFrame()
    n_rounds = {k: g["round"].nunique() for k, g in long.groupby(["N", "size"])}
    rows = []
    for (n, size), g in long.groupby(["N", "size"]):
        for tgt in targets:
            for fam in [f for f in family_order(g.family) if f.startswith("cluster")]:
                for method, hull in (("reported", False), ("hull", True)):
                    ratios, kind, notes = _round_ratios(g, fam, tgt, hull)
                    rows.append({"N": int(n), "target": tgt, "family": fam, "method": method,
                                 "ratios": ratios, "kind": kind, "notes": "; ".join(notes),
                                 "rounds_total": n_rounds[(n, size)]})
    if folder is not None:
        cf = crossfit_latency(folder, round_size, targets)
        for r in cf.to_dict("records"):
            want = [v for (n, _), v in n_rounds.items() if n == r["N"]]
            rows.append({**r, "method": "crossfit", "rounds_total": want[0] if want else 0})
    out = pd.DataFrame(rows)
    if out.empty:
        return out
    ci = [log_ratio_ci(r) for r in out.ratios]
    out["geomean"], out["lo"], out["hi"] = [c[0] for c in ci], [c[1] for c in ci], [c[2] for c in ci]
    out["n"] = out.ratios.map(len)
    alt = {"exact": "two-sided", "upper": "less", "lower": "greater"}
    out["p"] = [paired_log_p(r.ratios, alt[r.kind])
                if r.kind in alt and r.n == r.rounds_total and not r.notes else np.nan
                for r in out.itertuples()]
    order = {m: i for i, m in enumerate(SENS_METHODS)}
    out = (out.assign(_m=out.method.map(order)).sort_values(["N", "target", "family", "_m"])
              .drop(columns=["_m", "rounds_total"]).reset_index(drop=True))
    cols = ["N", "target", "family", "method", "ratios", "geomean", "lo", "hi", "kind", "p", "n", "notes"]
    return out[cols + [c for c in ("hash_recall", "family_recall") if c in out]]


def _sens_cell(r) -> str:
    """One method's result as text: "0.91x [0.61, 1.36]" with a bound marker."""
    if r is None or r.n == 0:
        return "no ratio"
    sign = {"upper": "<= ", "lower": ">= ", "none": "? "}.get(r.kind, "")
    txt = f"{sign}{r.geomean:.2f}x"
    if not np.isnan(r.lo):
        txt += f" [{r.lo:.2f}, {r.hi:.2f}]"
    if r.notes:
        txt += f" ({r.n} rounds)"
    return txt


def sensitivity_table(sens: pd.DataFrame, hull: bool = False) -> pd.DataFrame:
    """Display table: one row per (N, target, family), one column per analysis.
    `hull` says which analysis is the primary one of this report (column headings)."""
    names = ({"reported": "neighbouring settings", "hull": "convex hull (primary)",
              "crossfit": "cross-fitted latency"} if hull else
             {"reported": "as reported", "hull": "convex hull", "crossfit": "cross-fitted latency"})
    rows = []
    for (n, tgt, fam), g in sens.groupby(["N", "target", "family"], sort=False):
        row = {"N": n, "target": f"{tgt:.2f}", "family": fam}
        for m in SENS_METHODS:
            r = g[g.method == m]
            if m == "crossfit" and r.empty:
                continue
            row[names[m]] = _sens_cell(r.iloc[0] if len(r) else None)
        cf = g[g.method == "crossfit"]
        if len(cf) and cf.iloc[0].n:
            row["recall reached (hash / family)"] = (f"{cf.iloc[0].hash_recall:.3f} / "
                                                     f"{cf.iloc[0].family_recall:.3f}")
        rows.append(row)
    return pd.DataFrame(rows)


SENSITIVITY_NOTE = [
    "Each cell is the geometric mean over the rounds of (clustered speed / hash speed) at the "
    "same recall, with a 95% interval in brackets. **The interval is the result**: \"no clear "
    "difference\" above means the test found nothing, not that the two strategies are equal. An "
    "interval from 0.6 to 1.4 cannot tell a 40% loss from a 40% gain. \"<=\" / \">=\" mark bounds "
    "(one side's cheapest setting is already above the target).",
    "",
    "- **as reported**: the comparison above (best curve through neighbouring settings).",
    "- **convex hull**: the same, but the best curve is the convex hull of time per query against "
    "recall. Mixing two settings is what interpolating time means, and then any two settings "
    "may be mixed, not only neighbours.",
    "- **cross-fitted latency**: the settings are chosen on one latency run and their cost is "
    "measured on the other, so picking the best of many noisy values cannot flatter a strategy "
    "(cluster has more settings to pick from than hash). Cost here is the mean time of a query "
    "sent on its own, not QPS at 16 clients, so it answers a slightly different question; the "
    "last column shows the recall the chosen settings actually reached.",
    "",
    "These are checks made after the results were seen; none of them is a pre-registered test. "
    "Where the three columns agree, the conclusion does not depend on the analysis. Where they "
    "disagree, it does, and should be reported as such.",
]


# ------------------------------------------------------------------ chart
def plot(df: pd.DataFrame, folder: Path, name: str, title: str) -> str:
    """Recall-vs-throughput chart, one panel per number of shards.

    Every measured setting is a point with 95% error bars (faint when another setting
    of the same family beats it on both axes); the line is each family's best curve
    (smoothed QPS). The up-and-right corner is best. Saves folder/plots/<name>."""
    ns = sorted(df.N.unique())
    fig, axes = plt.subplots(1, len(ns), figsize=(4.6 * len(ns), 4.0), sharey=False, squeeze=False)
    for ax, n in zip(axes[0], ns):
        g = df[df.N == n]
        for fam in family_order(g.family):
            col, mk = style(fam, df.family.unique())
            pts = g[(g.family == fam) & g.qps.notna()]
            fr = frontier(pts)
            rest = pts.drop(fr.index)
            if len(rest):
                ax.scatter(rest.recall, rest.qps, color=col, marker=mk, s=14, alpha=0.3, linewidths=0)
            ax.errorbar(fr.recall, fr.qps,
                        xerr=[fr.recall - fr.recall_lo, fr.recall_hi - fr.recall],
                        yerr=[(fr.qps - fr.qps_lo).fillna(0), (fr.qps_hi - fr.qps).fillna(0)],
                        color=col, marker=mk, linestyle="none", markersize=5, capsize=2)
            ycurve = fr["qps_m"] if "qps_m" in fr else fr.qps
            ax.plot(fr.recall, ycurve, color=col, linewidth=1.2, label=fam)
            for r in (fr.itertuples() if fam in ("hash", "cluster") else []):
                ax.annotate(r.setting, (r.recall, r.qps), xytext=(4, 4), textcoords="offset points",
                            fontsize=6.5, color=MUTED)
        for tgt in (0.90, 0.95):
            ax.axvline(tgt, color="#bbbbbb", linewidth=0.8, linestyle=":")
        ax.set_title(f"{n} shards", fontsize=10)
        ax.set_xlabel("recall@10 (higher = better answers)", fontsize=8)
        ax.grid(alpha=0.25, linewidth=0.6)
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
        ax.tick_params(colors=MUTED, labelsize=8)
    axes[0][0].set_ylabel(f"throughput, QPS at {int(df.conc.max())} clients", fontsize=8)
    handles, labels = [], []
    for ax in axes[0]:
        for h, lab in zip(*ax.get_legend_handles_labels()):
            if lab not in labels:
                handles.append(h)
                labels.append(lab)
    fig.legend(handles, labels, loc="lower center", ncol=len(labels), fontsize=8, frameon=False)
    fig.suptitle(title, fontsize=11)
    fig.tight_layout(rect=(0, 0.07, 1, 0.95))
    out = folder / "plots"
    out.mkdir(parents=True, exist_ok=True)
    fig.savefig(out / name, dpi=150)
    plt.close(fig)
    return f"plots/{name}"


# ------------------------------------------------------------------ report
METHOD_NOTE = [
    "**How to read this (analysis version 3).** Throughput is first made non-increasing in "
    "efSearch and p for each strategy (doing more work cannot be faster; the rest is noise). "
    "The comparison table reads each strategy's best recall-vs-speed curve at exactly the "
    "target, interpolating the time per query. \">=\" means even the cheapest tested setting is "
    "above the target, so its value is a lower bound; a ratio then gets \"<=\" or \">=\", and "
    "\"?\" when both sides are lower bounds. The measured-settings table is descriptive only: "
    "it often compares hash at a recall well above the target.",
]
ROUND_NOTE = [
    "**Rounds.** Each round used a fresh k-means layout and measured both strategies in a "
    "random order, so the round is the unit of repetition. Recall intervals include the "
    "variation between layouts; latency and QPS intervals use the round means. Strategies are "
    "compared round by round: each round gives one exact-target ratio. The primary comparisons, "
    "fixed in advance, are plain cluster vs hash at recall 0.95 and 0.97; \"clearly\" needs their "
    "Holm-corrected paired t-test (on log ratios) below 0.05 AND every round agreeing. Other lines "
    "(replication, recall 0.90) are exploratory, with uncorrected p-values. With only a few rounds (the "
    "per-round ratios list them) only large, consistent differences can be shown. Hash "
    "does not depend on the k-means seed, so only its timing varies between rounds.",
]


HULL_NOTE = [
    "**Primary analysis: convex hull.** For this experiment the best curve of each strategy is the "
    "convex hull of time per query against recall, not the line through neighbouring settings "
    "(this was fixed before the experiment ran: docs/EXP10_ANALYSIS_PLAN.md). Interpolating time "
    "means running a share of the queries at one setting and the rest at another, and any two "
    "settings may be mixed that way. The comparison table, the round-by-round ratios and the tests "
    "below all use it.",
]


def report(folder: Path, title: str, intro: list[str], plot_name: str,
           round_size: int | None = None, no_test_reason: str | None = None,
           hull: bool = False) -> str | None:
    """Full equal-recall report for one results folder, as markdown text.

    Also writes folder/fair_comparison.csv (the load() table) and the plot; in round
    mode also folder/paired_tests.csv and folder/sensitivity.csv. Returns None when
    there is no usable data."""
    df = load(folder, round_size=round_size)
    if df is None or "qps" not in df:
        return None
    df.to_csv(folder / "fair_comparison.csv", index=False)
    tests = paired_tests(df, hull=hull) if round_size else None
    if tests is not None and len(tests):
        tests.assign(ratios=tests.ratios.map(lambda r: ";".join(f"{x:.4f}" for x in r))) \
            .to_csv(folder / "paired_tests.csv", index=False)
    md = [f"# {title}", ""] + intro + [""] + METHOD_NOTE + [""]
    if hull:
        md += HULL_NOTE + [""]
    if round_size:
        md += ROUND_NOTE + [""]
    f = findings(df, tests, no_test_reason, hull=hull)
    if f:
        md += ["## What the numbers say", ""] + f + [""]
    if round_size:
        sens = sensitivity(df, folder, round_size)
        if len(sens):
            sens.assign(ratios=sens.ratios.map(lambda r: ";".join(f"{x:.4f}" for x in r))) \
                .to_csv(folder / "sensitivity.csv", index=False)
            md += ["## How sure is this? Intervals and sensitivity checks", ""] + SENSITIVITY_NOTE + \
                  ["", md_table(sensitivity_table(sens, hull)), ""]
    miss = completeness(df)
    if miss:
        md += ["## Warning: incomplete configurations", "",
               "These settings are missing a round, so their comparison is less balanced:", ""] + miss + [""]
    md += ["## Throughput at exactly the target recall", "",
           "Each cell: queries per second on that strategy's best recall-vs-speed curve at exactly the "
           "target, and the ratio to hash at the same recall.", "",
           md_table(exact_recall_table(df, hull=hull)), "",
           f"![Recall vs throughput]({plot(df, folder, plot_name, title)})", "",
           "Points further right find more true neighbours; points higher serve more queries per second. "
           "Each line is a strategy's best curve; points are measured settings with 95% error bars (faint "
           "when another setting of the same strategy beats them on both axes). Dotted lines mark recall "
           "0.90 and 0.95. Only hash and plain cluster points on the curve are labelled.", "",
           "## Descriptive: fastest measured setting that reaches each target", "",
           "The fastest measured setting whose average recall reaches the target, the recall it actually "
           "achieved, and its throughput relative to hash's fastest such setting. Not a fair comparison on "
           "its own: hash is often well above the target.", "",
           md_table(equal_recall(df)), "",
           "## Every setting with 95% confidence intervals", "",
           md_table(ci_table(df)), ""]
    return "\n".join(md)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folder", nargs="?", default="exp8_fair_comparison", help="folder under results/")
    ap.add_argument("--round-size", type=int, help="latency repeats per round (Exp 9: 2)")
    ap.add_argument("--primary", choices=["neighbours", "hull"], default="neighbours",
                    help="how each strategy's best curve is read for the comparison and its tests: "
                         "between neighbouring settings (Experiments 8 and 9) or on the convex hull "
                         "(fixed in advance for Experiment 10)")
    a = ap.parse_args()
    fold = ROOT / "results" / a.folder
    text = report(fold, f"Fair comparison: {a.folder}", [], f"{a.folder[:5]}_recall_vs_qps.png",
                  round_size=a.round_size, hull=a.primary == "hull")
    if text:
        (fold / "FAIR_COMPARISON.md").write_text(text, encoding="utf-8")
        print("wrote", fold / "FAIR_COMPARISON.md")
    else:
        print("no usable results in", fold)
