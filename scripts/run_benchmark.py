"""Run the experiment grid: sizes x nodes x strategy x probes x workloads x repeats.

Examples
    python scripts/run_benchmark.py --quick              # 2-minute check on synthetic data
    python scripts/run_benchmark.py                      # full grid from config.yaml
    python scripts/run_benchmark.py --dataset msmarco --sizes 100000 --nodes 2 4

How the grid is walked (see main())
    for each dataset size:
        for each N (number of shards) and each "build" (strategy + replication share):
            build the router, start N shards, load every vector        -> build.csv
            for each "setting" (p, adaptive margin, efSearch):
                for each workload: latency runs (one per repeat)        -> summary.csv, runs/
                                   one throughput run per client count  -> throughput.csv
            optionally: insert new-topic data and re-cluster            -> drift.csv, recluster.csv

Run names (one file per latency run in runs/, also the "run" column of summary.csv)
    {strategy}[rep{X}]_p{p}[_ef{ef}]_n{N}_size{S}_{workload}[_d{delay}j{jitter}]_rep{r}
    adaptive_m{margin}[_ef{ef}]_n{N}_size{S}_{workload}[_d{delay}j{jitter}]_rep{r}

      rep{X}             cluster with boundary replication, X = percent stored twice (--replicate)
      _ef{ef}            only with --ef-sweep
      _d{delay}j{jitter} only when a network delay or jitter is set (--delay-ms / --jitter-ms)
    e.g. cluster_p1_n4_size100000_uniform_rep0, clusterrep10_p2_ef32_n4_size100000_skewed_rep2,
         hash_p4_n4_size100000_uniform_d1j2_rep0, adaptive_m0.05_n8_size100000_uniform_rep1

Outputs (results/, or results/<--out>/)
    runs/<run name>.csv     one row per query
    summary.csv             one row per run (latency percentiles, recall, fan-out, bytes)
    throughput.csv          QPS at each concurrency level
    build.csv               load time, shard sizes, balance (CV)
    drift.csv               balance, recall and insert latency as new-topic data arrives
    recluster.csv           cost and benefit of re-clustering after drift (--recluster)
    config_used[_d..j..].yaml   the exact settings of this run, after command-line overrides

All CSVs are appended to (header written only when the file is new), so column
order is part of the file format: never reorder the dictionaries below.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vecshard import data as D                                      # noqa: E402
from vecshard.cluster import LocalCluster                            # noqa: E402
from vecshard.coordinator import Coordinator                         # noqa: E402
from vecshard.metrics import (coeff_of_variation, exact_topk,        # noqa: E402
                              latency_summary, recall_at_k)
from vecshard.routers import ClusterRouter, make_router              # noqa: E402

RESULTS = ROOT / "results"   # default output folder; --out picks a sub-folder of it
WARMUP_QUERIES = 50          # unrecorded queries before every latency run


def log(msg: str) -> None:
    """Print a progress line with the wall-clock time (long runs are easier to follow)."""
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def append_csv(path: Path, rows: list[dict]) -> None:
    """Append rows to a CSV; write the header only if the file is new.

    Appending lets one results folder collect many runs (e.g. several network
    settings), but it also means the column order of `rows` must never change."""
    df = pd.DataFrame(rows)
    df.to_csv(path, mode="a", header=not path.exists(), index=False)


def get_dataset(cfg: dict, size: int) -> D.Dataset:
    """Load `size` corpus vectors plus queries (and drift data) for the configured dataset."""
    if cfg["dataset"] == "synthetic":
        drift_n = int(size * cfg["drift"]["share"])
        return D.synthetic(size, dim=cfg["dim"], n_queries=cfg["queries_per_run"],
                           drift_size=drift_n, seed=cfg["seed"])
    ds = D.load(cfg["dataset"], size, n_queries=cfg["queries_per_run"])
    if ds.drift is not None:  # same drift share as the synthetic runs (20% of the corpus by default)
        ds.drift = ds.drift[: max(1, int(size * cfg["drift"]["share"]))]
    return ds


def ground_truth(ds: D.Dataset, k: int) -> np.ndarray:
    """Exact top-k neighbours of every query (by brute force), cached in data/.

    Recall is measured against these. The cache key fingerprints the actual
    vectors, so a changed dataset never reuses stale answers."""
    h = hashlib.sha1(ds.corpus[:: max(1, len(ds.corpus) // 1000)].tobytes())
    h.update(ds.queries.tobytes())
    h.update(str(ds.corpus.shape).encode())
    cache = ROOT / "data" / f"gt_{ds.name}_k{k}_{h.hexdigest()[:12]}.npy"
    if cache.exists():
        return np.load(cache)
    log(f"computing exact ground truth for {ds.name} ...")
    gt = exact_topk(ds.corpus, ds.queries, k)
    np.save(cache, gt)
    return gt


def latency_run(co: Coordinator, ds: D.Dataset, gt: np.ndarray, order: np.ndarray, tag: dict,
                run_name: str, out: Path) -> dict:
    """Sequential queries: clean per-query latency with no queueing.

    Writes one row per query to out/runs/<run_name>.csv and returns one summary
    row (the `tag` columns first, then latency percentiles, recall and traffic)."""
    rows = []
    # Warm-up, not recorded: different queries, so every shard asked by this
    # setting has its index pages and its connection warm, not just the shards
    # that one repeated query happens to reach.
    for qi in order[: min(WARMUP_QUERIES, len(order))]:
        co.search(ds.queries[qi])
    for qi in order:
        ids, _, st, shards = co.search(ds.queries[qi])
        rows.append({"query": int(qi), "recall": recall_at_k(ids, gt[qi]),
                     "total_ms": st.total_ms, "route_ms": st.route_ms, "fanout_ms": st.fanout_ms,
                     "merge_ms": st.merge_ms, "slowest_shard_ms": st.slowest_shard_ms,
                     "max_index_ms": st.max_index_ms, "nodes": st.nodes_contacted,
                     "messages": st.messages, "bytes_sent": st.bytes_sent,
                     "bytes_recv": st.bytes_recv, "rounds": st.rounds,
                     "shards": "-".join(map(str, shards)),
                     "sum_index_ms": st.sum_index_ms})
    df = pd.DataFrame(rows)
    (out / "runs").mkdir(parents=True, exist_ok=True)
    df.to_csv(out / "runs" / f"{run_name}.csv", index=False)

    # load per shard: how unevenly the queries hit the nodes (hot-spot measure)
    hits = np.zeros(len(co.clients))
    for s in df["shards"]:
        for x in s.split("-"):
            hits[int(x)] += 1
    row = dict(tag)
    row.update(latency_summary(df["total_ms"]))
    row.update({"recall_at_k": df["recall"].mean(), "nodes_mean": df["nodes"].mean(),
                "messages_mean": df["messages"].mean(),
                "bytes_per_query": (df["bytes_sent"] + df["bytes_recv"]).mean(),
                "fanout_p99_ms": float(np.percentile(df["fanout_ms"], 99)),
                "route_mean_ms": df["route_ms"].mean(), "merge_mean_ms": df["merge_ms"].mean(),
                "query_load_cv": coeff_of_variation(hits),
                "second_round_share": float((df["rounds"] > 1).mean()),
                "busiest_shard_share": float(hits.max() / hits.sum())})
    return row


def throughput_run(co: Coordinator, ds: D.Dataset, order: np.ndarray, threads: int) -> float:
    """Queries per second with `threads` clients sending queries at the same time.

    Unlike latency_run, queries queue up here, so this measures capacity: how
    many queries the cluster can serve, not how fast a single one is."""
    qs = [ds.queries[i] for i in order]
    with ThreadPoolExecutor(max_workers=threads) as pool:
        list(pool.map(co.search, qs[: min(50, len(qs))]))  # warm-up
        t0 = time.perf_counter()
        list(pool.map(co.search, qs))
        return len(qs) / (time.perf_counter() - t0)


def _tp_worker(router, addrs: list, k: int, ef: int, probe: int, margin, max_probe,
               queries: np.ndarray, threads: int, barrier, out_q) -> None:
    """One coordinator in its own process (see throughput_run_processes)."""
    from vecshard.clients import GrpcShardClient
    clients = [GrpcShardClient(i, a) for i, a in enumerate(addrs)]
    co = Coordinator(router, clients, k=k, ef_search=ef, probe=probe,
                     adaptive_margin=margin, max_probe=max_probe)
    qs = list(queries)
    with ThreadPoolExecutor(max_workers=threads) as pool:
        list(pool.map(co.search, qs[: min(50, len(qs))]))  # warm-up
        barrier.wait(timeout=300)
        t0 = time.time()
        list(pool.map(co.search, qs))
        t1 = time.time()
    out_q.put((len(qs), t0, t1))
    for c in clients:
        c.close()


def throughput_run_processes(co: Coordinator, ds: D.Dataset, order: np.ndarray, threads: int,
                             processes: int) -> float:
    """Like throughput_run, but the clients are spread over `processes` coordinator
    PROCESSES (threads / processes threads each), each with its own gRPC connections,
    all started together. One Python process can be the bottleneck on a fast cluster
    (the GIL); this removes that limit. QPS = all queries / (last end - first start).
    Needs gRPC shards (clients with an address)."""
    import multiprocessing as mp
    addrs = [c.address for c in co.clients]
    ctx = mp.get_context("spawn")
    barrier, out_q = ctx.Barrier(processes + 1), ctx.Queue()
    qs = ds.queries[order]
    parts = np.array_split(np.arange(len(qs)), processes)
    per = max(1, threads // processes)
    procs = [ctx.Process(target=_tp_worker,
                         args=(co.router, addrs, co.k, co.ef, co.probe, co.adaptive_margin,
                               co.max_probe, qs[idx], per, barrier, out_q))
             for idx in parts]
    for p in procs:
        p.start()
    try:
        barrier.wait(timeout=300)
        res = [out_q.get(timeout=600) for _ in procs]
    finally:
        for p in procs:
            p.join(timeout=30)
            if p.is_alive():
                p.terminate()
    n = sum(r[0] for r in res)
    return n / (max(r[2] for r in res) - min(r[1] for r in res))


def drift_run(co: Coordinator, ds: D.Dataset, cfg: dict, tag: dict, next_id: int):
    """Insert data from topics the router never saw; watch balance and recall.
    Returns (rows, state) where state holds everything now stored, for re-clustering."""
    if ds.drift is None or len(ds.drift) == 0:
        return [], None
    rng = np.random.default_rng(cfg["seed"])
    drift = ds.drift[rng.permutation(len(ds.drift))]
    n_q = min(200, len(drift) // 10)
    dq, dins = drift[:n_q], drift[n_q:]          # held-out drift queries vs inserted drift data
    all_vecs = [ds.corpus]
    all_ids = [np.arange(len(ds.corpus), dtype=np.int64)]
    rows = []
    durable = bool(cfg["postgres"]["dsn"]) and cfg["postgres"]["durable_inserts"]

    # 1) streaming inserts, one vector at a time (per-insert latency)
    n_stream = min(cfg["drift"]["streaming_inserts"], len(dins))
    per_insert = []
    for i in range(n_stream):
        t0 = time.perf_counter()
        co.insert(dins[i:i + 1], np.array([next_id + i]), durable=durable)
        per_insert.append((time.perf_counter() - t0) * 1000.0)
    all_vecs.append(dins[:n_stream])
    all_ids.append(np.arange(next_id, next_id + n_stream))
    next_id += n_stream
    stream_stats = latency_summary(per_insert, prefix="insert_")

    # 2) bulk batches, measuring after each one
    rest = dins[n_stream:]
    for b, part in enumerate(np.array_split(rest, cfg["drift"]["batches"])):
        ids = np.arange(next_id, next_id + len(part), dtype=np.int64)
        res = co.insert(part, ids, durable=durable)
        next_id += len(part)
        all_vecs.append(part)
        all_ids.append(ids)
        corpus_now = np.vstack(all_vecs)
        ids_now = np.concatenate(all_ids)
        gt = exact_topk(corpus_now, dq, cfg["k"], ids=ids_now)
        rec = [recall_at_k(co.search(q)[0], g) for q, g in zip(dq, gt)]
        sizes = co.shard_sizes()
        row = dict(tag)
        row.update({"batch": b + 1, "inserted_drift": int(sum(len(v) for v in all_vecs[1:])),
                    "size_cv": coeff_of_variation(sizes), "max_shard_share": max(sizes) / sum(sizes),
                    "drift_query_recall": float(np.mean(rec)),
                    "bulk_index_ms_per_vec": res["index_ms"] / max(res["n"], 1),
                    "bulk_store_ms_per_vec": res["store_ms"] / max(res["n"], 1),
                    "bulk_route_ms": res["route_ms"]})
        row.update(stream_stats)
        rows.append(row)
        log(f"   drift batch {b + 1}: size CV={row['size_cv']:.3f} recall={row['drift_query_recall']:.3f}")
    state = {"vectors": np.vstack(all_vecs), "ids": np.concatenate(all_ids),
             "recent": np.vstack(all_vecs[1:]), "drift_queries": dq}
    return rows, state


def recluster_run(co: Coordinator, ds: D.Dataset, cfg: dict, n: int, strategy: str,
                  state: dict, methods: list[str], durable: bool) -> list[dict]:
    """After new-topic data has arrived: compare doing nothing with two ways of
    re-clustering, and measure what each costs and what it gives back.

      none         keep the old clusters (the state the drift run left behind)
      incremental  learn new clusters from the recent data only; old clusters stay
      full         re-run k-means on everything and re-partition from scratch

    Cost = k-means time, vectors that change shard (and their MB), and the time
    to rebuild the shards. Benefit = balance (size CV) and recall at p=1 and p=2."""
    vecs, ids, dq = state["vectors"], state["ids"], state["drift_queries"]
    order = D.workload(ds, "uniform", cfg["queries_per_run"], seed=cfg["seed"])
    nq = ds.queries[order]
    gt_normal = exact_topk(vecs, nq, cfg["k"], ids=ids)
    gt_drift = exact_topk(vecs, dq, cfg["k"], ids=ids)
    base_router = co.router
    old_owner = base_router.assign(vecs, ids)
    rows = []

    def measure(method: str, cost: dict) -> None:
        sizes = co.shard_sizes()
        probes = [n] if strategy == "hash" else [p for p in (1, 2) if p <= n]
        for p in probes:
            co.probe = p
            lat, rec_n, nodes = [], [], []
            for q, g in zip(nq, gt_normal):
                r_ids, _, st, _ = co.search(q)
                lat.append(st.total_ms)
                rec_n.append(recall_at_k(r_ids, g))
                nodes.append(st.nodes_contacted)
            rec_d = [recall_at_k(co.search(q)[0], g) for q, g in zip(dq, gt_drift)]
            row = {"strategy": strategy, "N": n, "size": int(len(ds.corpus)),
                   "stored_vectors": int(len(vecs)), "method": method, "p": p,
                   "size_cv": coeff_of_variation(sizes), "max_shard_share": max(sizes) / sum(sizes),
                   "recall_normal": float(np.mean(rec_n)), "recall_new_topic": float(np.mean(rec_d)),
                   "p50_ms": float(np.percentile(lat, 50)), "p99_ms": float(np.percentile(lat, 99)),
                   "nodes_mean": float(np.mean(nodes))}
            row.update(cost)
            rows.append(row)
            log(f"   recluster {method} p={p}: CV={row['size_cv']:.3f} recall normal="
                f"{row['recall_normal']:.3f} new-topic={row['recall_new_topic']:.3f} "
                f"p50={row['p50_ms']:.2f}ms")

    zero = {"kmeans_s": 0.0, "vectors_moved": 0, "moved_share": 0.0, "moved_mb": 0.0,
            "rebuild_s": 0.0}
    measure("none", zero)
    if strategy != "cluster":
        return rows

    for method in methods:
        if method == "none":
            continue
        t0 = time.perf_counter()
        if method == "incremental":
            r = copy.deepcopy(base_router).extend(state["recent"], vecs)
        elif method == "full":
            r = ClusterRouter(n, over_factor=cfg["cluster_router"]["over_factor"],
                              seed=cfg["seed"]).fit(
                vecs, sample_size=cfg["cluster_router"].get("train_sample", 100_000))
        else:
            raise ValueError(method)
        kmeans_s = time.perf_counter() - t0
        new_owner = r.assign(vecs, ids)
        moved = int((new_owner != old_owner).sum())
        # Rebuild: empty every shard and reload under the new layout. This is an
        # upper bound on the work; a production system would copy only the
        # moved vectors (HNSW cannot delete cheaply, so shards are rebuilt).
        t1 = time.perf_counter()
        for c in co.clients:
            c.reset()
        co.router = r
        co.insert(vecs, ids, durable=durable)
        co.finalize()
        rebuild_s = time.perf_counter() - t1
        measure(method, {"kmeans_s": kmeans_s, "vectors_moved": moved,
                         "moved_share": moved / len(vecs),
                         "moved_mb": moved * vecs.shape[1] * 4 / 1e6, "rebuild_s": rebuild_s})
    co.router = base_router
    return rows


def check_postgres(dsn_template: str, backend: str) -> None:
    """Fail fast with a clear message if PostgreSQL is not reachable."""
    try:
        import psycopg
        from vecshard.storage import ensure_database
        dsn = dsn_template.format(shard=0)
        ensure_database(dsn)
        with psycopg.connect(dsn, autocommit=True) as c:
            ver = c.execute("SHOW server_version").fetchone()[0]
            vec = c.execute("SELECT default_version FROM pg_available_extensions "
                            "WHERE name = 'vector'").fetchone()
    except Exception as e:  # noqa: BLE001
        raise SystemExit(f"cannot reach PostgreSQL at {dsn_template!r}: {e}\n"
                         "Start it with: python scripts/pg.py start")
    if backend == "pgvector" and not vec:
        raise SystemExit("PostgreSQL is up but the pgvector extension is not installed")
    log(f"PostgreSQL {ver} reachable; pgvector {vec[0] if vec else 'not installed (bytea storage)'}")


# ---------------------------------------------------------------- command line
def build_parser() -> argparse.ArgumentParser:
    """Every command-line flag. Flags left out fall back to config.yaml."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(ROOT / "config.yaml"))
    ap.add_argument("--dataset")
    ap.add_argument("--sizes", type=int, nargs="+")
    ap.add_argument("--nodes", type=int, nargs="+")
    ap.add_argument("--repeats", type=int)
    ap.add_argument("--ef", type=int, help="override ef_search")
    ap.add_argument("--mode", choices=["grpc", "inprocess", "external"])
    ap.add_argument("--backend", choices=["faiss", "hnswlib", "flat", "pgvector"])
    ap.add_argument("--pg-dsn", help='e.g. "postgresql://postgres@localhost:5440/vecshard_{shard}"')
    ap.add_argument("--no-pg", action="store_true", help="ignore postgres.dsn from config.yaml")
    ap.add_argument("--strategies", nargs="+", choices=["hash", "cluster", "adaptive"],
                    help="which partition strategies to run (default: config.yaml)")
    ap.add_argument("--concurrency", type=int, nargs="+", help="client threads for QPS runs")
    ap.add_argument("--tp-repeats", type=int, help="repeat each throughput measurement")
    ap.add_argument("--tp-processes", type=int, default=1,
                    help="spread the throughput clients over this many coordinator processes "
                         "(gRPC shards only; default 1 = one process, as in Experiments 1-10)")
    ap.add_argument("--probes", type=int, nargs="+")
    ap.add_argument("--delay-ms", type=float, help="fixed network delay per shard call")
    ap.add_argument("--jitter-ms", type=float, help="plus random delay per call (exponential mean)")
    ap.add_argument("--adaptive-margins", type=float, nargs="+",
                    help="margins to test for the 'adaptive' strategy, e.g. 0 0.05 0.1")
    ap.add_argument("--max-probe", type=int, help="adaptive: most shards a query may ask")
    ap.add_argument("--recluster", nargs="+", choices=["none", "incremental", "full"],
                    help="after the drift run, compare these re-clustering methods")
    ap.add_argument("--ef-sweep", type=int, nargs="+",
                    help="run every setting at each of these HNSW efSearch values, e.g. 16 32 64 128 "
                         "(gives each strategy its own speed-vs-recall curve)")
    ap.add_argument("--replicate", type=float, nargs="+",
                    help="cluster only: boundary replication shares to test, e.g. 0 0.1 0.2 "
                         "(0.1 = the 10%% of vectors nearest a shard border get a second copy)")
    ap.add_argument("--rep-offset", type=int, default=0,
                    help="number repeats from this value (and draw new query samples), so several "
                         "invocations can add rounds to the same --out folder, e.g. 0, 2, 4")
    ap.add_argument("--router-seed", type=int,
                    help="k-means seed for the cluster router (default: the main seed); vary it "
                         "between rounds to include layout-to-layout variation in the results")
    ap.add_argument("--settle-s", type=float,
                    help="after loading a layout: wait this many seconds, then send unrecorded "
                         "queries to every shard, before the first measurement (lets background "
                         "work from the load finish, so the first setting is not penalised)")
    ap.add_argument("--shuffle-settings", action="store_true",
                    help="measure the settings of each layout in a random order (seeded by the main "
                         "seed + --rep-offset) instead of the fixed p / efSearch order")
    ap.add_argument("--workloads", nargs="+", choices=["uniform", "skewed"])
    ap.add_argument("--queries", type=int, help="queries per latency run")
    ap.add_argument("--out", help="results sub-folder, e.g. msmarco_pg (default: results/)")
    ap.add_argument("--no-drift", action="store_true")
    ap.add_argument("--quick", action="store_true", help="tiny grid to check everything works")
    return ap


def apply_overrides(cfg: dict, a: argparse.Namespace) -> dict:
    """Copy each command-line flag that was given onto its config.yaml key.

    The resulting cfg is saved as config_used*.yaml next to the results, so
    every results folder records exactly what was run."""
    if a.quick:
        cfg.update(sizes=[20000], nodes=[2, 4], repeats=1, queries_per_run=300,
                   throughput_queries=400, concurrency=[1, 4])
        cfg["drift"].update(batches=2, streaming_inserts=100)
    for key in ("dataset", "sizes", "nodes", "repeats"):
        if getattr(a, key):
            cfg[key] = getattr(a, key)
    if a.ef:
        cfg["index"]["ef_search"] = a.ef
    if a.mode:
        cfg["network"]["mode"] = a.mode
    if a.backend:
        cfg["index"]["backend"] = a.backend
    if a.no_drift:
        cfg["drift"]["enabled"] = False
    if a.pg_dsn:
        cfg["postgres"]["dsn"] = a.pg_dsn
    if a.no_pg:
        cfg["postgres"]["dsn"] = ""
    if a.strategies:
        cfg["strategies"] = a.strategies
    if a.concurrency:
        cfg["concurrency"] = a.concurrency
    if a.tp_repeats:
        cfg["throughput_repeats"] = a.tp_repeats
    if a.tp_processes > 1:
        if cfg["network"]["mode"] == "inprocess":
            raise SystemExit("--tp-processes needs gRPC shards (--mode grpc or external)")
        cfg["tp_processes"] = a.tp_processes
    if a.probes:
        cfg["probes"] = a.probes
    if a.delay_ms is not None:
        cfg["network"]["delay_ms"] = a.delay_ms
    if a.jitter_ms is not None:
        cfg["network"]["jitter_ms"] = a.jitter_ms
    cfg["network"].setdefault("jitter_ms", 0.0)
    if a.adaptive_margins:
        cfg["adaptive_margins"] = a.adaptive_margins
    cfg.setdefault("adaptive_margins", [0.0, 0.05, 0.1])
    if a.max_probe:
        cfg["max_probe"] = a.max_probe
    cfg["recluster"] = a.recluster or []
    cfg["ef_sweep"] = a.ef_sweep or []
    cfg["replicate"] = a.replicate or [0.0]
    if a.workloads:
        cfg["workloads"] = a.workloads
    if a.queries:
        cfg["queries_per_run"] = a.queries
    cfg["rep_offset"] = a.rep_offset
    if a.settle_s is not None:
        cfg["settle_s"] = a.settle_s
    if a.shuffle_settings:
        cfg["shuffle_settings"] = True
    if a.router_seed is not None:
        cfg["router_seed"] = a.router_seed
    return cfg


# ---------------------------------------------------------------- the grid
def plan_builds(cfg: dict) -> list[tuple[str, float]]:
    """(strategy, replication share) pairs. Each one is a separate shard layout to load.

    Only plain cluster sharding is tried with boundary replication; hash and
    adaptive always store each vector once."""
    builds = []
    for strategy in cfg["strategies"]:
        fracs = cfg["replicate"] if strategy == "cluster" else [0.0]
        builds += [(strategy, float(f)) for f in fracs]
    return builds


def plan_settings(strategy: str, n: int, cfg: dict, efs: list[int]) -> list[tuple]:
    """(p, margin, ef) query settings to measure on one loaded layout of n shards.

      hash      always asks all n shards                -> p = n, margin = None
      cluster   asks the p nearest shards, p <= n        -> one setting per p in cfg["probes"]
      adaptive  decides p per query (stored as p = 0)    -> one setting per margin
    Every setting is repeated at each efSearch value in `efs`."""
    if strategy == "hash":
        settings = [(n, None)]
    elif strategy == "cluster":
        settings = [(p, None) for p in cfg["probes"] if p <= n]
    else:  # adaptive: p is decided per query; sweep the margin instead
        settings = [(0, m) for m in cfg["adaptive_margins"]]
    return [(p, m, ef) for p, m in settings for ef in efs]


def setting_labels(strategy: str, p: int, margin: float | None, ef: int, rep_frac: float,
                   ef_sweep: bool) -> tuple[str, str]:
    """(variant, vname) for one setting.

    variant: human-readable label used in tables and plots, e.g. "hash (all N)",
             "cluster+rep10% p=1", "adaptive m=0.05", plus " ef=32" with an ef sweep.
    vname:   file-name-safe prefix of the run name, e.g. "clusterrep10_p1", "adaptive_m0.05",
             plus "_ef32" with an ef sweep."""
    rtag = f"+rep{rep_frac * 100:g}%" if rep_frac else ""   # label for replication
    eftag = f" ef={ef}" if ef_sweep else ""
    variant = ("hash (all N)" if strategy == "hash" else
               f"cluster{rtag} p={p}" if strategy == "cluster" else
               f"adaptive m={margin:g}") + eftag
    vname = (f"{strategy}{'rep' + format(rep_frac * 100, 'g') if rep_frac else ''}_p{p}"
             if margin is None else f"adaptive_m{margin:g}")
    if ef_sweep:
        vname += f"_ef{ef}"
    return variant, vname


def run_name(vname: str, n: int, size: int, workload: str, net_tag: str, rep: int) -> str:
    """Unique name of one latency run; also the file name under runs/."""
    return f"{vname}_n{n}_size{size}_{workload}{net_tag}_rep{rep}"


@dataclass
class RunContext:
    """What stays fixed while one dataset size is measured."""
    cfg: dict
    ds: D.Dataset
    gt: np.ndarray        # exact top-k answers, to score recall
    ids: np.ndarray       # vector ids 0..len(corpus)-1
    size: int
    out: Path             # results folder for this run
    delay_ms: float
    jitter_ms: float
    net_tag: str          # "" or "_d{delay}j{jitter}", part of every run name


@dataclass
class Layout:
    """One loaded shard layout: a strategy on n shards, as recorded in build.csv."""
    strategy: str
    n: int
    rep_frac: float       # share of vectors stored twice (boundary replication)
    storage: str          # "memory", "postgres-..." (reported by the shards)
    sizes: list[int]      # vectors per shard, replicas included


def load_layout(co: Coordinator, clients: list, ex: RunContext, strategy: str, n: int,
                rep_frac: float, router_ms: float) -> Layout:
    """Insert the whole corpus through the coordinator, then record the build in build.csv."""
    cfg, ix, size = ex.cfg, ex.cfg["index"], ex.size
    log(f"[{strategy} N={n} size={size}] loading ...")
    res = co.insert(ex.ds.corpus, ex.ids, durable=bool(cfg["postgres"]["dsn"]))
    t_b = time.perf_counter()
    build_ms = co.finalize()            # pgvector: CREATE INDEX ... USING hnsw
    build_wall_s = time.perf_counter() - t_b
    sizes = co.shard_sizes()
    storage = clients[0].storage()
    append_csv(ex.out / "build.csv", [{
        "strategy": strategy, "N": n, "size": size, "backend": ix["backend"],
        "replicate": rep_frac, "stored_copies": sum(sizes) / size,
        "storage": storage, "router_build_ms": router_ms, "delay_ms": ex.delay_ms,
        "jitter_ms": ex.jitter_ms,
        "load_wall_s": res["wall_ms"] / 1000, "index_ms_per_vec": res["index_ms"] / size,
        "store_ms_per_vec": res["store_ms"] / size,
        "pg_index_build_wall_s": build_wall_s,
        "pg_index_build_max_shard_s": max(build_ms) / 1000 if build_ms else 0.0,
        "size_cv": coeff_of_variation(sizes),
        "shard_sizes": "-".join(map(str, sizes))}])
    log(f"   loaded in {res['wall_ms'] / 1000:.1f}s"
        + (f" + index build {build_wall_s:.1f}s" if build_wall_s > 0.05 else "")
        + f", shard sizes {sizes}, storage={storage}")
    return Layout(strategy, n, rep_frac, storage, sizes)


def measure_setting(co: Coordinator, ex: RunContext, lay: Layout, p: int, margin: float | None,
                    ef: int) -> None:
    """Measure one query setting on every workload: latency runs, then throughput."""
    cfg, ix, size, n, strategy = ex.cfg, ex.cfg["index"], ex.size, lay.n, lay.strategy
    co.probe = p
    co.adaptive_margin = margin
    co.ef = ef
    variant, vname = setting_labels(strategy, p, margin, ef, lay.rep_frac, bool(cfg["ef_sweep"]))
    for wl in cfg["workloads"]:
        # Latency: each repeat uses a different (seeded) query order.
        for rep in range(cfg.get("rep_offset", 0), cfg.get("rep_offset", 0) + cfg["repeats"]):
            order = D.workload(ex.ds, wl, cfg["queries_per_run"], seed=cfg["seed"] + rep)
            name = run_name(vname, n, size, wl, ex.net_tag, rep)
            tag = {"run": name, "strategy": strategy, "p": p, "N": n, "size": size,
                   "workload": wl, "rep": rep, "ef_search": ef,
                   "replicate": lay.rep_frac, "stored_copies": sum(lay.sizes) / size,
                   "mode": cfg["network"]["mode"], "backend": ix["backend"],
                   "storage": lay.storage, "variant": variant,
                   "margin": margin if margin is not None else np.nan,
                   "delay_ms": ex.delay_ms, "jitter_ms": ex.jitter_ms}
            row = latency_run(co, ex.ds, ex.gt, order, tag, name, ex.out)
            append_csv(ex.out / "summary.csv", [row])
            log(f"   {name}: recall={row['recall_at_k']:.3f} "
                f"p50={row['p50_ms']:.2f}ms p99={row['p99_ms']:.2f}ms nodes={row['nodes_mean']:.1f}")
        # Throughput: one fixed query order, measured at every client count.
        order = D.workload(ex.ds, wl, cfg["throughput_queries"], seed=cfg["seed"] + 99)
        tp = []
        tp0 = cfg.get("rep_offset", 0)
        for tr in range(tp0, tp0 + cfg.get("throughput_repeats", 1)):
            for c in cfg["concurrency"]:
                if cfg.get("tp_processes", 1) > 1:
                    qps = throughput_run_processes(co, ex.ds, order, c, cfg["tp_processes"])
                else:
                    qps = throughput_run(co, ex.ds, order, c)
                tp.append({"strategy": strategy, "p": p, "N": n, "size": size,
                           "workload": wl, "concurrency": c, "qps": qps,
                           "ef_search": ef, "replicate": lay.rep_frac,
                           "backend": ix["backend"], "tp_rep": tr,
                           "variant": variant, "delay_ms": ex.delay_ms, "jitter_ms": ex.jitter_ms,
                           "margin": margin if margin is not None else np.nan})
                log(f"   throughput {variant} {wl} c={c}: {qps:,.0f} QPS")
        append_csv(ex.out / "throughput.csv", tp)


def measure_drift(co: Coordinator, ex: RunContext, lay: Layout) -> None:
    """Insert new-topic data (drift.csv), then optionally compare re-clustering (recluster.csv).

    Hash asks all n shards; cluster asks the 2 nearest (or 1 if n = 1)."""
    cfg, n, strategy = ex.cfg, lay.n, lay.strategy
    co.probe = n if strategy == "hash" else min(2, n)
    tag = {"strategy": strategy, "p": co.probe, "N": n, "size": ex.size,
           "backend": cfg["index"]["backend"], "storage": lay.storage,
           "delay_ms": ex.delay_ms, "jitter_ms": ex.jitter_ms}
    rows, state = drift_run(co, ex.ds, cfg, tag, next_id=len(ex.ds.corpus))
    if rows:
        append_csv(ex.out / "drift.csv", rows)
    if state is not None and cfg["recluster"]:
        rc = recluster_run(co, ex.ds, cfg, n, strategy, state, cfg["recluster"],
                           durable=bool(cfg["postgres"]["dsn"]))
        append_csv(ex.out / "recluster.csv", rc)


def settle(co: Coordinator, ex: RunContext, n: int, seconds: float) -> None:
    """Pause after a load, then touch every shard with unrecorded queries.

    Loading leaves background work behind (PostgreSQL flushing, memory being
    paged in), which otherwise lands on whichever setting is measured first."""
    log(f"   settling {seconds:g}s, then warming every shard ...")
    time.sleep(seconds)
    p, margin = co.probe, co.adaptive_margin
    co.probe, co.adaptive_margin = n, None          # ask all n shards
    try:
        for q in ex.ds.queries[:200]:
            co.search(q)
    finally:
        co.probe, co.adaptive_margin = p, margin


def run_build(ex: RunContext, n: int, strategy: str, rep_frac: float) -> None:
    """Everything measured on one shard layout: build the router, start n shards,
    load the corpus, measure every query setting, then (optionally) drift."""
    cfg, ix = ex.cfg, ex.cfg["index"]
    t0 = time.perf_counter()
    router = make_router("cluster" if strategy == "adaptive" else strategy, n,
                         ex.ds.corpus, cfg["cluster_router"]["over_factor"],
                         cfg.get("router_seed", cfg["seed"]), replicate_frac=rep_frac,
                         train_sample=cfg["cluster_router"].get("train_sample", 100_000))
    router_ms = (time.perf_counter() - t0) * 1000.0
    cluster = LocalCluster(n, ex.ds.dim, mode=cfg["network"]["mode"],
                           base_port=cfg["network"]["base_port"], backend=ix["backend"],
                           M=ix["M"], ef_construction=ix["ef_construction"],
                           ef_search=ix["ef_search"],
                           pg_dsn=cfg["postgres"]["dsn"] or None,
                           delay_ms=ex.delay_ms, jitter_ms=ex.jitter_ms)
    with cluster as clients:
        co = Coordinator(router, clients, k=cfg["k"], ef_search=ix["ef_search"])
        lay = load_layout(co, clients, ex, strategy, n, rep_frac, router_ms)

        efs = cfg["ef_sweep"] or [ix["ef_search"]]
        if strategy == "adaptive":
            co.max_probe = cfg.get("max_probe") or n
        settings = plan_settings(strategy, n, cfg, efs)
        if cfg.get("shuffle_settings"):
            rng = np.random.default_rng([cfg["seed"], cfg.get("rep_offset", 0), n,
                                         int(strategy == "hash"), int(round(rep_frac * 1000))])
            settings = [settings[i] for i in rng.permutation(len(settings))]
            log("   setting order: " + ", ".join(
                setting_labels(strategy, p, m, ef, rep_frac, bool(cfg["ef_sweep"]))[1]
                for p, m, ef in settings))
        if cfg.get("settle_s"):
            settle(co, ex, n, float(cfg["settle_s"]))
        for p, margin, ef in settings:
            measure_setting(co, ex, lay, p, margin, ef)

        co.adaptive_margin = None
        co.ef = ix["ef_search"]
        if cfg["drift"]["enabled"] and strategy != "adaptive":
            measure_drift(co, ex, lay)


def planned_run_names(cfg: dict, net_tag: str) -> list[str]:
    """Every latency-run name this invocation will write, worked out before any work starts."""
    names = []
    efs = cfg["ef_sweep"] or [cfg["index"]["ef_search"]]
    first = cfg.get("rep_offset", 0)
    for size in cfg["sizes"]:
        for n in cfg["nodes"]:
            for strategy, rep_frac in plan_builds(cfg):
                for p, margin, ef in plan_settings(strategy, n, cfg, efs):
                    _, vname = setting_labels(strategy, p, margin, ef, rep_frac, bool(cfg["ef_sweep"]))
                    for wl in cfg["workloads"]:
                        for rep in range(first, first + cfg["repeats"]):
                            names.append(run_name(vname, n, size, wl, net_tag, rep))
    return names


def refuse_existing_runs(out: Path, names: list[str]) -> None:
    """Never mix two measurements under one name: summary.csv would hold both rows
    while runs/ kept only the newer per-query file. Checked before anything is written."""
    clash = [nm for nm in names if (out / "runs" / f"{nm}.csv").exists()]
    if clash:
        raise SystemExit(f"{len(clash)} run(s) already exist in {out}, e.g. {clash[0]}. "
                         "Use a new --out, or --rep-offset to add a further round.")


def main() -> None:
    a = build_parser().parse_args()
    cfg = apply_overrides(yaml.safe_load(open(a.config)), a)
    if cfg["index"]["backend"] == "pgvector" and not cfg["postgres"]["dsn"]:
        raise SystemExit("backend pgvector needs postgres.dsn in config.yaml (or --pg-dsn)")
    if cfg["postgres"]["dsn"]:
        check_postgres(cfg["postgres"]["dsn"], cfg["index"]["backend"])

    out = ROOT / "results" / a.out if a.out else RESULTS
    out.mkdir(parents=True, exist_ok=True)
    net = cfg["network"]
    dly, jit = float(net["delay_ms"]), float(net["jitter_ms"])
    net_tag = f"_d{dly:g}j{jit:g}" if (dly or jit) else ""
    refuse_existing_runs(out, planned_run_names(cfg, net_tag))
    round_tag = f"_repoff{cfg['rep_offset']}" if cfg.get("rep_offset") else ""
    cfg_file = out / f"config_used{net_tag}{round_tag}.yaml"
    k = 2
    while cfg_file.exists():         # several invocations into one folder: keep every config
        cfg_file = out / f"config_used{net_tag}{round_tag}_{k}.yaml"
        k += 1
    cfg_file.write_text(yaml.safe_dump(cfg))

    for size in cfg["sizes"]:
        ds = get_dataset(cfg, size)
        if ds.dim != cfg["dim"]:
            cfg["dim"] = ds.dim
        gt = ground_truth(ds, cfg["k"])
        ids = np.arange(len(ds.corpus), dtype=np.int64)
        log(f"dataset {ds.name}: {len(ds.corpus):,} vectors x {ds.dim} dims, {len(ds.queries)} queries")
        ex = RunContext(cfg, ds, gt, ids, size, out, dly, jit, net_tag)
        builds = plan_builds(cfg)
        for n in cfg["nodes"]:
            for strategy, rep_frac in builds:
                run_build(ex, n, strategy, rep_frac)
    log("done. Plot with: python scripts/plot_results.py")


if __name__ == "__main__":
    main()
