# Experiment 6 - shards in Docker containers

Each shard in its own Linux container pinned to one CPU core, PostgreSQL 18 + pgvector 0.8.7 in its own container, a container network between them - all on the same laptop (Docker inside WSL), so this is separate processes and network stacks, not separate machines. Compared with the local no-delay runs of Experiment 2 (shards as Windows processes, PostgreSQL 16). 100K vectors, uniform queries. Latency and recall: median of 3 runs. Throughput: one measurement per setting.

## First Docker run (2 and 4 shards)

| N | variant | recall | Docker p50 ms | Docker p99 ms | Docker QPS@16 | local p50 ms | local p99 ms | local QPS@16 |
|---|---|---|---|---|---|---|---|---|
| 2 | cluster p=1 | 0.775 | 3.08 | 5.5 | 894 | 2.0 | 2.99 | 1309 |
| 2 | cluster p=2 | 0.988 | 3.64 | 7.92 | 487 | 3.13 | 4.43 | 712 |
| 2 | hash (all N) | 0.989 | 3.41 | 7.67 | 424 | 2.78 | 4.54 | 767 |
| 4 | cluster p=1 | 0.673 | 3.13 | 11.86 | 702 | 2.24 | 3.21 | 1274 |
| 4 | cluster p=2 | 0.843 | 3.95 | 6.74 | 431 | 3.12 | 4.57 | 687 |
| 4 | cluster p=3 | 0.941 | 4.89 | 9.85 | 297 | 4.43 | 6.69 | 499 |
| 4 | hash (all N) | 0.992 | 7.93 | 28.9 | 77 | 5.96 | 10.2 | 373 |

In this run hash with 4 shards got slower with every repeat (p99 14 -> 29 -> 37 ms), and the clustering runs right after it also slowed in their last repeat - a sign that something else on the laptop was busy at that time. So the 4-shard part was rerun (6b).

## 6b. Rerun of the 4-shard part (each throughput point measured 3 times)

| N | variant | recall | Docker p50 ms | Docker p99 ms | Docker QPS@16 | local p50 ms | local p99 ms | local QPS@16 |
|---|---|---|---|---|---|---|---|---|
| 4 | cluster p=1 | 0.673 | 3.23 | 18.89 | 723 | 2.24 | 3.21 | 1274 |
| 4 | cluster p=2 | 0.843 | 3.86 | 7.25 | 395 | 3.12 | 4.57 | 687 |
| 4 | cluster p=3 | 0.941 | 5.45 | 12.21 | 291 | 4.43 | 6.69 | 499 |
| 4 | hash (all N) | 0.992 | 7.05 | 14.28 | 190 | 5.96 | 10.2 | 373 |

Throughput spread over the 3 measurements: cluster p=1 721-732; cluster p=2 385-428; cluster p=3 268-293; hash (all N) 181-197 QPS.

**Docker throughput as a share of local:** cluster p=1 57%; cluster p=2 57%; cluster p=3 58%; hash (all N) 51%. At 4 shards the slowdown is similar for every strategy (hash, which asks every shard, loses a little more), so the order of the strategies is the same in containers. This was checked at 4 shards only.

**p99 per repeat (min-max) in Docker:** cluster p=1 12.9-19.8 ms; cluster p=2 6.9-10.2 ms; cluster p=3 11.0-21.9 ms; hash (all N) 12.5-40.3 ms. Tail latency in Docker on this laptop is noisy for every strategy (Docker runs inside WSL, sharing 4 cores with Windows), so compare medians (p50) and throughput rather than single p99 values.

What to read from it: the strategies keep the same order and the same recall in containers. Absolute times differ because the setups differ (Linux containers, one pinned core per shard, PostgreSQL 18, a container network, Docker running inside WSL). The containers share one laptop, so this does not show what separate machines would do.
