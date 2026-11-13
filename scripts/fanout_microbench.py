"""How much does a shard call cost when the shard has (almost) nothing to search?

The 23 Oct review found that throughput on the laptop is set by the NUMBER of
shard calls, not by the search work inside them: QPS x shards asked stayed near
1,000-1,350 whatever the setting. This script measures that fixed cost directly.

It starts N real shard processes (gRPC, as in every experiment) and sends
ordinary Search calls to shards that are EMPTY, so the index does no work: what
is left is Python, gRPC, the loopback network and the coordinator. Optionally
(--loaded) the same calls go to shards holding a small index, to compare.

For each N and each fan-out f (how many of the N shards one query asks):
    latency   sequential queries: median / p99 time per query, and per call
    capacity  queries per second with several client threads, and calls per second

Examples
    python scripts/fanout_microbench.py                      # N = 1 2 4 8, empty shards
    python scripts/fanout_microbench.py --nodes 4 8 --clients 1 16 --loaded 20000
    python scripts/fanout_microbench.py --mode inprocess     # no gRPC: the coordinator alone
    python scripts/fanout_microbench.py --coordinators 1 2 4 --nodes 1 2 4 --out fanout_coordinators
                                                             # several coordinator processes at once

Output: results/<--out>/fanout_microbench.csv (default out: fanout_microbench) and a
table on screen. Run it on mains power with nothing else busy on the machine.
"""
from __future__ import annotations

import argparse
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vecshard.cluster import LocalCluster          # noqa: E402
from vecshard.coordinator import Coordinator       # noqa: E402
from vecshard.routers import HashRouter            # noqa: E402


class FirstShards:
    """Router that asks the first `f` shards: the fan-out is set, nothing else changes."""

    def __init__(self, f: int) -> None:
        self.f = f

    def route(self, query, p=None):
        return list(range(self.f))


def measure(co: Coordinator, queries: np.ndarray, clients: int, warmup: int = 200) -> dict:
    """Sequential latency (clients == 1) or capacity with `clients` threads."""
    for q in queries[:warmup]:
        co.search(q)
    if clients == 1:
        total, index = [], []
        t0 = time.perf_counter()
        for q in queries:
            st = co.search(q)[2]
            total.append(st.total_ms)
            index.append(st.sum_index_ms)
        wall = time.perf_counter() - t0
        return {"qps": len(queries) / wall, "p50_ms": float(np.percentile(total, 50)),
                "p99_ms": float(np.percentile(total, 99)), "index_ms_mean": float(np.mean(index))}
    with ThreadPoolExecutor(max_workers=clients) as pool:
        list(pool.map(co.search, queries[:warmup]))
        t0 = time.perf_counter()
        stats = [r[2] for r in pool.map(co.search, queries)]
        wall = time.perf_counter() - t0
    total = [s.total_ms for s in stats]
    return {"qps": len(queries) / wall, "p50_ms": float(np.percentile(total, 50)),
            "p99_ms": float(np.percentile(total, 99)),
            "index_ms_mean": float(np.mean([s.sum_index_ms for s in stats]))}


class FixedShards:
    """Router that always asks the same given shards."""

    def __init__(self, shards: list[int]) -> None:
        self.shards = shards

    def route(self, query, p=None):
        return list(self.shards)


def _coordinator_worker(idx: int, addrs: list[str], shards: list[int], dim: int, threads: int,
                        seconds: float, barrier, out_q) -> None:
    """One coordinator in its OWN process: connect, warm up, wait for the common
    start signal, then send queries from `threads` client threads for `seconds`."""
    import threading

    from vecshard.clients import GrpcShardClient

    clients = [GrpcShardClient(i, a) for i, a in enumerate(addrs)]
    for s in shards:
        clients[s].wait_ready(timeout=30)
    co = Coordinator(FixedShards(shards), clients, k=10, ef_search=16)
    queries = np.random.default_rng(100 + idx).normal(size=(500, dim)).astype(np.float32)
    for q in queries[:200]:
        co.search(q)
    counts = [0] * threads
    barrier.wait(timeout=120)
    t0 = time.perf_counter()
    stop = t0 + seconds

    def run(t: int) -> None:
        i = t
        while time.perf_counter() < stop:
            co.search(queries[i % len(queries)])
            i += 1
            counts[t] += 1

    ts = [threading.Thread(target=run, args=(t,)) for t in range(threads)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    out_q.put((idx, sum(counts), time.perf_counter() - t0))
    for c in clients:
        c.close()


def coordinators_run(a, out: Path) -> None:
    """Does the limit sit in the coordinator process? Run K coordinator processes at
    once against the same empty shards and add up their calls per second.

    Two placements are measured for every K:
      same shard      every coordinator asks shard 0 only. If the total rises with K,
                      one coordinator process (Python, gRPC client) was the limit,
                      not the shard.
      spread          coordinator i starts at shard i (mod N), so the load is spread
                      over the shards. If the total rises here but not above, the
                      single shard process was the limit.
    If neither rises, the machine itself (CPU cores, loopback) is the limit."""
    import multiprocessing as mp

    ctx = mp.get_context("spawn")
    csv = out / "fanout_coordinators.csv"
    threads = max(a.clients)
    rows = []
    for n in a.nodes:
        with LocalCluster(n, a.dim, mode="grpc", backend="faiss", base_port=a.base_port,
                          log_dir=out / "logs"):
            addrs = [f"127.0.0.1:{a.base_port + i}" for i in range(n)]
            for f in [x for x in a.fanout if x <= n]:
                for place in (["same shard"] if n == f else ["same shard", "spread"]):
                    for k in a.coordinators:
                        for rep in range(a.repeats):
                            barrier, q = ctx.Barrier(k + 1), ctx.Queue()
                            procs = []
                            for i in range(k):
                                first = 0 if place == "same shard" else i % n
                                shards = [(first + j) % n for j in range(f)]
                                p = ctx.Process(target=_coordinator_worker,
                                                args=(i, addrs, shards, a.dim, threads, a.seconds, barrier, q))
                                p.start()
                                procs.append(p)
                            barrier.wait(timeout=120)          # everyone is warm: start together
                            res = [q.get(timeout=a.seconds + 120) for _ in range(k)]
                            for p in procs:
                                p.join(timeout=30)
                            qps = sum(c / el for _, c, el in res)
                            rows.append({"N": n, "fanout": f, "placement": place, "coordinators": k,
                                         "threads_each": threads, "rep": rep, "qps": qps,
                                         "calls_per_s": qps * f,
                                         "calls_per_s_per_coordinator": qps * f / k})
                            print(time.strftime("%H:%M:%S"),
                                  f"N={n} fan-out={f} {place:10s} coordinators={k} rep={rep}: "
                                  f"{qps:7,.0f} QPS  {qps * f:7,.0f} calls/s in total", flush=True)
    df = pd.DataFrame(rows)
    df.to_csv(csv, mode="a", header=not csv.exists(), index=False)
    med = (df.groupby(["N", "fanout", "placement", "coordinators"], sort=False)
             [["qps", "calls_per_s", "calls_per_s_per_coordinator"]].median().round(0))
    print("\nMedian over repeats:")
    with pd.option_context("display.width", 200):
        print(med.to_string())
    print(f"\nwrote {csv}")
    print("Reading it: if calls_per_s grows with the number of coordinators on the SAME shard, one\n"
          "coordinator process was the limit. If it grows only when spread over shards, one shard\n"
          "process was. If it does not grow at all, the machine (CPU cores, loopback) is the limit.\n"
          f"This laptop has few cores: {threads} threads per coordinator and every shard compete for them.")


def fanouts(n: int) -> list[int]:
    """1, 2, 4, ... up to and including n."""
    f = sorted({1, n} | {x for x in (2, 4, 8, 16) if x < n})
    return f


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--nodes", type=int, nargs="+", default=[1, 2, 4, 8], help="shard counts to start")
    ap.add_argument("--clients", type=int, nargs="+", default=[1, 4, 16],
                    help="client threads (1 = sequential latency)")
    ap.add_argument("--queries", type=int, default=2000, help="queries per measurement")
    ap.add_argument("--repeats", type=int, default=3, help="repeat every measurement this often")
    ap.add_argument("--dim", type=int, default=384)
    ap.add_argument("--loaded", type=int, default=0,
                    help="also measure with this many random vectors per shard (0 = empty shards only)")
    ap.add_argument("--ef", type=int, default=16, help="efSearch for the --loaded measurement")
    ap.add_argument("--mode", choices=["grpc", "inprocess"], default="grpc")
    ap.add_argument("--base-port", type=int, default=50351)
    ap.add_argument("--out", default="fanout_microbench", help="folder under results/")
    ap.add_argument("--coordinators", type=int, nargs="+",
                    help="run this many coordinator PROCESSES at once (e.g. 1 2 4) against the same "
                         "empty shards, to see whether one coordinator process is the limit; "
                         "uses the largest --clients value as threads per coordinator")
    ap.add_argument("--fanout", type=int, nargs="+", default=[1],
                    help="with --coordinators: shards asked per query (default 1)")
    ap.add_argument("--seconds", type=float, default=5.0,
                    help="with --coordinators: length of each measurement")
    a = ap.parse_args()

    out = ROOT / "results" / a.out
    out.mkdir(parents=True, exist_ok=True)
    if a.coordinators:
        if a.mode != "grpc":
            raise SystemExit("--coordinators needs --mode grpc (separate processes talk over gRPC)")
        coordinators_run(a, out)
        return
    csv = out / "fanout_microbench.csv"
    rng = np.random.default_rng(0)
    queries = rng.normal(size=(a.queries, a.dim)).astype(np.float32)
    rows = []
    for n in a.nodes:
        with LocalCluster(n, a.dim, mode=a.mode, backend="faiss", base_port=a.base_port,
                          log_dir=out / "logs") as clients:
            for state in (["empty"] + (["loaded"] if a.loaded else [])):
                co = Coordinator(HashRouter(n), clients, k=10, ef_search=a.ef)
                if state == "loaded":
                    vecs = rng.normal(size=(a.loaded * n, a.dim)).astype(np.float32)
                    co.insert(vecs, np.arange(len(vecs), dtype=np.int64), durable=False)
                for f in fanouts(n):
                    co.router = FirstShards(f)
                    for c in a.clients:
                        for rep in range(a.repeats):
                            m = measure(co, queries, c)
                            row = {"mode": a.mode, "shards": state, "N": n, "fanout": f, "clients": c,
                                   "rep": rep, "qps": m["qps"], "calls_per_s": m["qps"] * f,
                                   "p50_ms": m["p50_ms"], "p99_ms": m["p99_ms"],
                                   "ms_per_call": m["p50_ms"] / f, "index_ms_mean": m["index_ms_mean"]}
                            rows.append(row)
                            print(time.strftime("%H:%M:%S"),
                                  f"{state:6s} N={n} fan-out={f} clients={c:2d} rep={rep}: "
                                  f"{m['qps']:7,.0f} QPS  {m['qps'] * f:7,.0f} calls/s  "
                                  f"p50 {m['p50_ms']:.2f} ms", flush=True)
    df = pd.DataFrame(rows)
    df.to_csv(csv, mode="a", header=not csv.exists(), index=False)

    med = (df.groupby(["shards", "N", "fanout", "clients"], sort=False)
             [["qps", "calls_per_s", "p50_ms", "ms_per_call", "index_ms_mean"]].median().round(2))
    print("\nMedian over repeats:")
    print(med.to_string())
    print(f"\nwrote {csv}")
    print("Reading it: if calls_per_s stays about the same while fan-out grows, a fixed cost per\n"
          "shard call limits throughput, whatever the index does. Compare --mode inprocess (no\n"
          "gRPC) with the default to see how much of that cost is gRPC and the loopback network.")


if __name__ == "__main__":
    main()
