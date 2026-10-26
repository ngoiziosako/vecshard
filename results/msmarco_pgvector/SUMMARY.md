# Results: msmarco_pgvector

Index backend: **pgvector**; storage: **postgres-pgvector-index**. Repeats combined by median; latency is per query, sequential, in milliseconds.

## 100,000 vectors, skewed queries

| N | strategy | recall@10 | p50 ms | p99 ms | shards asked | KB/query | busiest shard share | QPS @16 clients |
|---|---|---|---|---|---|---|---|---|
| 2 | cluster p=1 | 0.808 | 4.16 | 12.59 | 1.0 | 1.6 | 0.594 | 765 |
| 2 | cluster p=2 | 0.99 | 5.09 | 9.25 | 2.0 | 3.2 | 0.5 | 422 |
| 2 | hash (all N) | 0.992 | 5.43 | 10.44 | 2.0 | 3.2 | 0.5 | 400 |
| 4 | cluster p=1 | 0.682 | 3.82 | 5.1 | 1.0 | 1.6 | 0.371 | 814 |
| 4 | cluster p=2 | 0.857 | 4.73 | 6.74 | 2.0 | 3.2 | 0.304 | 452 |
| 4 | cluster p=3 | 0.942 | 6.31 | 9.54 | 3.0 | 4.7 | 0.287 | 302 |
| 4 | hash (all N) | 0.994 | 9.06 | 22.47 | 4.0 | 6.3 | 0.25 | 216 |

## 100,000 vectors, uniform queries

| N | strategy | recall@10 | p50 ms | p99 ms | shards asked | KB/query | busiest shard share | QPS @16 clients |
|---|---|---|---|---|---|---|---|---|
| 2 | cluster p=1 | 0.779 | 4.2 | 6.23 | 1.0 | 1.6 | 0.55 | 540 |
| 2 | cluster p=2 | 0.991 | 5.51 | 9.12 | 2.0 | 3.2 | 0.5 | 439 |
| 2 | hash (all N) | 0.991 | 5.44 | 30.98 | 2.0 | 3.2 | 0.5 | 346 |
| 4 | cluster p=1 | 0.673 | 3.88 | 5.63 | 1.0 | 1.6 | 0.33 | 703 |
| 4 | cluster p=2 | 0.846 | 4.72 | 6.69 | 2.0 | 3.2 | 0.285 | 444 |
| 4 | cluster p=3 | 0.942 | 6.19 | 9.59 | 3.0 | 4.7 | 0.265 | 278 |
| 4 | hash (all N) | 0.996 | 9.1 | 15.48 | 4.0 | 6.3 | 0.25 | 173 |

## Key findings

- **100,000 vectors, N=2:** hash recall 0.991 at 5.44 ms. Cluster p=1: recall 0.779 (-0.212), 4.20 ms (-23%). Cluster p=2: recall 0.991 (+0.000), 5.51 ms (+1%).
- **100,000 vectors, N=4:** hash recall 0.996 at 9.10 ms. Cluster p=1: recall 0.673 (-0.323), 3.88 ms (-57%). Cluster p=2: recall 0.846 (-0.150), 4.72 ms (-48%). Cluster p=3: recall 0.942 (-0.054), 6.19 ms (-32%).
- **Throughput, 100,000 vectors, N=2, 16 clients:** cluster p=1 540 QPS vs hash 346 QPS (1.6x).
- **Throughput, 100,000 vectors, N=4, 16 clients:** cluster p=1 703 QPS vs hash 173 QPS (4.1x).
- **Drift, 100,000 vectors, N=2** (after inserting new-topic data): cluster CV 0.107, recall on new topics 0.998; hash CV 0.002, recall on new topics 0.999.
- **Drift, 100,000 vectors, N=4** (after inserting new-topic data): hash CV 0.005, recall on new topics 0.999; cluster CV 0.071, recall on new topics 0.836.

## Load and build

| strategy | N | size | storage | load_wall_s | pg_index_build_wall_s | size_cv |
|---|---|---|---|---|---|---|
| hash | 2 | 100000 | postgres-pgvector-index | 5.153 | 219.513 | 0.002 |
| cluster | 2 | 100000 | postgres-pgvector-index | 2.478 | 67.523 | 0.002 |
| hash | 4 | 100000 | postgres-pgvector-index | 2.24 | 80.8 | 0.006 |
| cluster | 4 | 100000 | postgres-pgvector-index | 1.984 | 57.419 | 0.004 |

