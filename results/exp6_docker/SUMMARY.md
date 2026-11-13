# Results: exp6_docker - FIRST RUN, superseded for 4 shards

> **Superseded for the 4-shard rows (note added 13 Nov 2026).**
>
> This page summarises the first Docker run only. In that run hash on 4 shards slowed down
> with every repeat (p99 14 -> 29 -> 37 ms) while something else was busy on the laptop, and
> its throughput was measured once: **77 QPS**. The 4-shard part was rerun with every
> throughput point measured 3 times (`results/exp6_docker_rerun_n4/`): hash **190 QPS**
> (181-197), cluster p=1 723 QPS (721-732). So the "9.1x" below is not a result; the rerun
> gives about 3.8x, and that still compares cluster at recall 0.67 with hash at 0.99.
>
> Use `results/exp6_docker/RESULTS.md`, which reports both runs side by side.
> The 2-shard rows below were not rerun. Containers ran on the same laptop (Docker inside WSL).



Index backend: **faiss**; storage: **postgres-pgvector**. Repeats combined by median; latency is per query, sequential, in milliseconds.

## 100,000 vectors, uniform queries

| N | strategy | recall@10 | p50 ms | p99 ms | shards asked | KB/query | busiest shard share | QPS @16 clients |
|---|---|---|---|---|---|---|---|---|
| 2 | cluster p=1 | 0.775 | 3.08 | 5.5 | 1.0 | 1.6 | 0.55 | 894 |
| 2 | cluster p=2 | 0.988 | 3.64 | 7.92 | 2.0 | 3.2 | 0.5 | 487 |
| 2 | hash (all N) | 0.989 | 3.41 | 7.67 | 2.0 | 3.2 | 0.5 | 424 |
| 4 | cluster p=1 | 0.673 | 3.13 | 11.86 | 1.0 | 1.6 | 0.33 | 702 |
| 4 | cluster p=2 | 0.843 | 3.95 | 6.74 | 2.0 | 3.2 | 0.285 | 431 |
| 4 | cluster p=3 | 0.941 | 4.89 | 9.85 | 3.0 | 4.7 | 0.265 | 297 |
| 4 | hash (all N) | 0.992 | 7.93 | 28.9 | 4.0 | 6.3 | 0.25 | 77 |

## Key findings

- **100,000 vectors, N=2:** hash recall 0.989 at 3.41 ms. Cluster p=1: recall 0.775 (-0.213), 3.08 ms (-9%). Cluster p=2: recall 0.988 (-0.001), 3.64 ms (+7%).
- **100,000 vectors, N=4:** hash recall 0.992 at 7.93 ms. Cluster p=1: recall 0.673 (-0.320), 3.13 ms (-60%). Cluster p=2: recall 0.843 (-0.149), 3.95 ms (-50%). Cluster p=3: recall 0.941 (-0.051), 4.89 ms (-38%).
- **Throughput, 100,000 vectors, N=2, 16 clients:** cluster p=1 894 QPS vs hash 424 QPS (2.1x).
- **Throughput, 100,000 vectors, N=4, 16 clients:** cluster p=1 702 QPS vs hash 77 QPS (9.1x).

## Load and build

| strategy | N | size | storage | load_wall_s | pg_index_build_wall_s | size_cv |
|---|---|---|---|---|---|---|
| hash | 2 | 100000 | postgres-pgvector | 103.039 | 0.003 | 0.002 |
| cluster | 2 | 100000 | postgres-pgvector | 80.293 | 0.005 | 0.002 |
| hash | 4 | 100000 | postgres-pgvector | 57.199 | 0.005 | 0.006 |
| cluster | 4 | 100000 | postgres-pgvector | 46.066 | 0.006 | 0.004 |

