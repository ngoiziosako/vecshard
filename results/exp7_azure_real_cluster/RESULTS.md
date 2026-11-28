# Experiment 7 - a real cluster on Azure (separate machines)

> **Status (added 27 Nov 2026):** run on 9 Oct 2026 and kept local until now. This is an early, exploratory run: it compares the strategies at fixed settings, not at equal recall, with one k-means layout, 3 repeats and p of at most 3. Experiment 11 (`results/exp11_azure/`) redid the Azure comparison properly, at equal recall with 5 rounds. The Azure setup scripts used for this run are not published.
>
> **Correction:** the third finding below claims that for cluster sharding "more machines = more queries in parallel". The data do not support this. Cluster throughput fell from 2 to 4 machines (p=1: 2,629 to 2,390 QPS; p=2: 1,669 to 1,522 QPS). The 2-vCPU coordinator, which also ran PostgreSQL, is the likely limit. The finding is left as written so the record stays unchanged.

Azure for Students, region Denmark East. Coordinator: Standard_DS2_v2 (2 vCPU) running PostgreSQL 16 + pgvector and the benchmark. Shards: 4 x Standard_F1s (1 vCPU, 2 GB), one shard per machine, talking over the private virtual network (gRPC). Same test as the laptop (Exp 2, no delay) and Docker (Exp 6b): 100K MS MARCO vectors, uniform queries, 3 repeats, median.

Real cluster vs the laptop (Exp 2, no delay) and Docker (Exp 6/6b):

| N | variant | recall | Azure p50 / p99 ms | laptop p50 / p99 ms | Docker p50 / p99 ms | Azure qps@16 | laptop qps@16 | Docker qps@16 |
|---|---|---|---|---|---|---|---|---|
| 2 | cluster p=1 | 0.775 | 1.53 / 2.37 | 2.00 / 2.99 | 3.08 / 5.50 | 2629 | 1309 | 894 |
| 2 | cluster p=2 | 0.988 | 1.79 / 2.74 | 3.13 / 4.43 | 3.64 / 7.92 | 1669 | 712 | 487 |
| 2 | hash (all N) | 0.989 | 1.72 / 2.80 | 2.78 / 4.54 | 3.41 / 7.67 | 1748 | 767 | 424 |
| 4 | cluster p=1 | 0.673 | 1.73 / 2.88 | 2.24 / 3.21 | 3.23 / 18.89 | 2390 | 1274 | 723 |
| 4 | cluster p=2 | 0.843 | 1.92 / 2.89 | 3.12 / 4.57 | 3.86 / 7.25 | 1522 | 687 | 395 |
| 4 | cluster p=3 | 0.941 | 2.11 / 3.20 | 4.43 / 6.69 | 5.45 / 12.21 | 1139 | 499 | 291 |
| 4 | hash (all N) | 0.992 | 2.18 / 3.27 | 5.96 / 10.20 | 7.05 / 14.28 | 991 | 373 | 190 |

**Key findings on real machines:**

- N=2: hash recall 0.989, p50 1.72 ms, 1,748 QPS; cluster p=1 recall 0.775, p50 1.53 ms, 2,629 QPS (1.5x hash).
- N=4: hash recall 0.992, p50 2.18 ms, 991 QPS; cluster p=1 recall 0.673, p50 1.73 ms, 2,390 QPS (2.4x hash).
- Going from 2 to 4 shards, hash p50 1.72 -> 2.18 ms and throughput 1,748 -> 991 QPS. Every hash query occupies every shard, so adding machines does not add query capacity for hash - it only adds network calls per query (each shard's search gets cheaper, but the per-call cost stays). Cluster p=1 sends each query to one machine, so more machines = more queries in parallel. This is the scale-out argument for clustering, measured on real separate machines with no CPU sharing.
- The partition-strategy picture (recall per shard asked, cluster faster but less accurate) is the same as on the laptop and in Docker; real machines remove the CPU contention that inflated the laptop's numbers, especially for hash.

## 7b. Scaled up: 1,000,000 vectors on the same cluster

| N | variant | recall | p50 ms | p99 ms | qps@16 |
|---|---|---|---|---|---|
| 2 | cluster p=1 | 0.788 | 1.6 | 2.52 | 2600 |
| 2 | cluster p=2 | 0.982 | 1.87 | 2.68 | 1669 |
| 2 | hash (all N) | 0.984 | 1.67 | 2.55 | 1633 |
| 4 | cluster p=1 | 0.687 | 1.69 | 2.53 | 2402 |
| 4 | cluster p=2 | 0.862 | 1.91 | 2.84 | 1524 |
| 4 | cluster p=3 | 0.941 | 2.09 | 3.07 | 1145 |
| 4 | hash (all N) | 0.991 | 2.2 | 3.08 | 993 |

Load times (1M vectors, durable copy written to PostgreSQL): hash N=2: 382 s; cluster N=2: 347 s; hash N=4: 183 s; cluster N=4: 159 s.
