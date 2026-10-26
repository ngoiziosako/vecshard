# Results: msmarco_faiss_pg

Index backend: **faiss**; storage: **postgres-pgvector**. Repeats combined by median; latency is per query, sequential, in milliseconds.

## 100,000 vectors, skewed queries

| N | strategy | recall@10 | p50 ms | p99 ms | shards asked | KB/query | busiest shard share | QPS @16 clients |
|---|---|---|---|---|---|---|---|---|
| 2 | cluster p=1 | 0.807 | 2.81 | 37.06 | 1.0 | 1.6 | 0.594 | 1184 |
| 2 | cluster p=2 | 0.99 | 4.28 | 13.05 | 2.0 | 3.2 | 0.5 | 679 |
| 2 | hash (all N) | 0.986 | 3.55 | 19.17 | 2.0 | 3.2 | 0.5 | 706 |
| 4 | cluster p=1 | 0.68 | 2.72 | 6.98 | 1.0 | 1.6 | 0.371 | 927 |
| 4 | cluster p=2 | 0.857 | 3.58 | 9.58 | 2.0 | 3.2 | 0.304 | 584 |
| 4 | cluster p=3 | 0.941 | 5.47 | 9.73 | 3.0 | 4.7 | 0.287 | 337 |
| 4 | hash (all N) | 0.993 | 6.87 | 13.48 | 4.0 | 6.3 | 0.25 | 291 |

## 100,000 vectors, uniform queries

| N | strategy | recall@10 | p50 ms | p99 ms | shards asked | KB/query | busiest shard share | QPS @16 clients |
|---|---|---|---|---|---|---|---|---|
| 2 | cluster p=1 | 0.775 | 2.49 | 6.41 | 1.0 | 1.6 | 0.55 | 1139 |
| 2 | cluster p=2 | 0.988 | 3.69 | 10.39 | 2.0 | 3.2 | 0.5 | 539 |
| 2 | hash (all N) | 0.989 | 3.63 | 7.72 | 2.0 | 3.2 | 0.5 | 711 |
| 4 | cluster p=1 | 0.673 | 2.65 | 5.89 | 1.0 | 1.6 | 0.33 | 787 |
| 4 | cluster p=2 | 0.843 | 4.29 | 20.96 | 2.0 | 3.2 | 0.285 | 440 |
| 4 | cluster p=3 | 0.941 | 5.38 | 14.37 | 3.0 | 4.7 | 0.265 | 278 |
| 4 | hash (all N) | 0.992 | 7.71 | 25.93 | 4.0 | 6.3 | 0.25 | 183 |

## 500,000 vectors, skewed queries

| N | strategy | recall@10 | p50 ms | p99 ms | shards asked | KB/query | busiest shard share | QPS @16 clients |
|---|---|---|---|---|---|---|---|---|
| 2 | cluster p=1 | 0.795 | 2.36 | 5.25 | 1.0 | 1.6 | 0.608 | 1154 |
| 2 | cluster p=2 | 0.983 | 3.53 | 6.47 | 2.0 | 3.2 | 0.5 | 661 |
| 2 | hash (all N) | 0.989 | 3.56 | 12.73 | 2.0 | 3.2 | 0.5 | 286 |
| 4 | cluster p=1 | 0.708 | 2.6 | 9.48 | 1.0 | 1.6 | 0.429 | 816 |
| 4 | cluster p=2 | 0.873 | 4.12 | 14.68 | 2.0 | 3.2 | 0.338 | 491 |
| 4 | cluster p=3 | 0.957 | 5.86 | 14.12 | 3.0 | 4.8 | 0.296 | 301 |
| 4 | hash (all N) | 0.992 | 8.94 | 26.71 | 4.0 | 6.3 | 0.25 | 237 |

## 500,000 vectors, uniform queries

| N | strategy | recall@10 | p50 ms | p99 ms | shards asked | KB/query | busiest shard share | QPS @16 clients |
|---|---|---|---|---|---|---|---|---|
| 2 | cluster p=1 | 0.797 | 2.38 | 4.25 | 1.0 | 1.6 | 0.515 | 1136 |
| 2 | cluster p=2 | 0.984 | 3.55 | 6.48 | 2.0 | 3.2 | 0.5 | 668 |
| 2 | hash (all N) | 0.986 | 3.49 | 7.18 | 2.0 | 3.2 | 0.5 | 695 |
| 4 | cluster p=1 | 0.701 | 2.72 | 9.8 | 1.0 | 1.6 | 0.327 | 885 |
| 4 | cluster p=2 | 0.869 | 4.28 | 11.04 | 2.0 | 3.2 | 0.318 | 501 |
| 4 | cluster p=3 | 0.956 | 6.1 | 23.03 | 3.0 | 4.8 | 0.281 | 343 |
| 4 | hash (all N) | 0.992 | 8.56 | 31.46 | 4.0 | 6.3 | 0.25 | 250 |

## Key findings

- **100,000 vectors, N=2:** hash recall 0.989 at 3.63 ms. Cluster p=1: recall 0.775 (-0.213), 2.49 ms (-31%). Cluster p=2: recall 0.988 (-0.001), 3.69 ms (+2%).
- **100,000 vectors, N=4:** hash recall 0.992 at 7.71 ms. Cluster p=1: recall 0.673 (-0.320), 2.65 ms (-66%). Cluster p=2: recall 0.843 (-0.149), 4.29 ms (-44%). Cluster p=3: recall 0.941 (-0.051), 5.38 ms (-30%).
- **500,000 vectors, N=2:** hash recall 0.986 at 3.49 ms. Cluster p=1: recall 0.797 (-0.189), 2.38 ms (-32%). Cluster p=2: recall 0.984 (-0.002), 3.55 ms (+2%).
- **500,000 vectors, N=4:** hash recall 0.992 at 8.56 ms. Cluster p=1: recall 0.701 (-0.291), 2.72 ms (-68%). Cluster p=2: recall 0.869 (-0.123), 4.28 ms (-50%). Cluster p=3: recall 0.956 (-0.037), 6.10 ms (-29%).
- **Throughput, 100,000 vectors, N=2, 16 clients:** cluster p=1 1,139 QPS vs hash 711 QPS (1.6x).
- **Throughput, 100,000 vectors, N=4, 16 clients:** cluster p=1 787 QPS vs hash 183 QPS (4.3x).
- **Throughput, 500,000 vectors, N=2, 16 clients:** cluster p=1 1,136 QPS vs hash 695 QPS (1.6x).
- **Throughput, 500,000 vectors, N=4, 16 clients:** cluster p=1 885 QPS vs hash 250 QPS (3.5x).
- **Drift, 100,000 vectors, N=2** (after inserting new-topic data): cluster CV 0.107, recall on new topics 0.995; hash CV 0.002, recall on new topics 0.999.
- **Drift, 100,000 vectors, N=4** (after inserting new-topic data): cluster CV 0.071, recall on new topics 0.836; hash CV 0.005, recall on new topics 0.999.
- **Drift, 500,000 vectors, N=2** (after inserting new-topic data): cluster CV 0.051, recall on new topics 0.991; hash CV 0.001, recall on new topics 0.993.
- **Drift, 500,000 vectors, N=4** (after inserting new-topic data): hash CV 0.001, recall on new topics 0.995; cluster CV 0.082, recall on new topics 0.882.

## Load and build

| strategy | N | size | storage | load_wall_s | pg_index_build_wall_s | size_cv |
|---|---|---|---|---|---|---|
| hash | 2 | 100000 | postgres-pgvector | 77.948 | 0.005 | 0.002 |
| cluster | 2 | 100000 | postgres-pgvector | 74.91 | 0.004 | 0.002 |
| hash | 4 | 100000 | postgres-pgvector | 65.373 | 0.005 | 0.006 |
| cluster | 4 | 100000 | postgres-pgvector | 62.578 | 0.009 | 0.004 |
| hash | 2 | 500000 | postgres-pgvector | 486.681 | 0.007 | 0.001 |
| cluster | 2 | 500000 | postgres-pgvector | 404.665 | 0.004 | 0.0 |
| hash | 4 | 500000 | postgres-pgvector | 410.858 | 0.012 | 0.001 |
| cluster | 4 | 500000 | postgres-pgvector | 368.117 | 0.008 | 0.001 |

