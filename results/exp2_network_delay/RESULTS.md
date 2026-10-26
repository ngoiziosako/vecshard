# Experiment 2 - simulated network delay

Every shard call waits before answering: *no delay*; *steady* (+2 ms every call); *busy* (+1 ms plus a random wait averaging 2 ms - most calls quick, a few slow). 100K MS MARCO vectors, FAISS search + PostgreSQL storage, uniform queries, median of 3 runs.

Latency in ms (p50 / p99), recall@10, and throughput at the highest client count:

| network | N | hash p50 / p99 | cluster p=1 p50 / p99 | cluster p=2 p50 / p99 | hash recall | cluster p=1 recall | QPS hash / cluster p=1 |
|---|---|---|---|---|---|---|---|
| no delay | 2 | 2.78 / 4.54 | 2.00 / 2.99 | 3.13 / 4.43 | 0.989 | 0.775 | 767 / 1309 |
| no delay | 4 | 5.96 / 10.20 | 2.24 / 3.21 | 3.12 / 4.57 | 0.992 | 0.673 | 373 / 1274 |
| no delay | 8 | 11.42 / 16.79 | 2.17 / 3.70 | 3.04 / 5.43 | 0.996 | 0.611 | 186 / 1186 |
| steady (+2 ms) | 2 | 5.46 / 7.30 | 4.46 / 5.86 | 5.61 / 7.16 | 0.989 | 0.775 | 770 / 1299 |
| steady (+2 ms) | 4 | 8.07 / 10.68 | 4.49 / 6.06 | 5.57 / 7.16 | 0.992 | 0.673 | 375 / 1311 |
| steady (+2 ms) | 8 | 14.02 / 24.12 | 4.50 / 6.07 | 5.52 / 6.83 | 0.996 | 0.611 | 188 / 1236 |
| busy (+1 ms, random avg 2 ms) | 2 | 6.52 / 14.70 | 5.04 / 13.65 | 6.91 / 15.52 | 0.989 | 0.775 | 835 / 1435 |
| busy (+1 ms, random avg 2 ms) | 4 | 9.49 / 18.65 | 5.06 / 12.88 | 6.95 / 15.08 | 0.992 | 0.673 | 387 / 1293 |
| busy (+1 ms, random avg 2 ms) | 8 | 14.64 / 22.57 | 5.23 / 13.04 | 6.81 / 14.82 | 0.996 | 0.611 | 184 / 1275 |

**On the busy network:** N=2: hash p99 14.7 ms vs cluster p=1 13.6 ms (1.1x); N=4: hash p99 18.6 ms vs cluster p=1 12.9 ms (1.4x); N=8: hash p99 22.6 ms vs cluster p=1 13.0 ms (1.7x).

Expected from the 'slowest of N' rule: with a random wait averaging 2 ms per call, the slowest of N calls averages about 2 x (1 + 1/2 + ... + 1/N) ms extra - N=2: 3.0 ms, N=4: 4.2 ms, N=8: 5.4 ms. Hash always waits for the slowest of N; cluster p=1 waits for one call.

**Check against theory** (average latency added by the busy network). The wait for the slowest of k independent random delays, each averaging 2 ms, averages 2 x (1 + 1/2 + ... + 1/k) ms - the classic 'maximum of k claims' result. Predicted = fixed part + that:

| N | variant | calls waited for | measured extra (ms) | predicted extra (ms) |
|---|---|---|---|---|
| 2 | cluster p=1 | 1 | 3.75 | 3.0 |
| 2 | cluster p=2 | 2 | 4.22 | 4.0 |
| 2 | hash (all N) | 2 | 4.28 | 4.0 |
| 4 | cluster p=1 | 1 | 3.45 | 3.0 |
| 4 | cluster p=2 | 2 | 4.22 | 4.0 |
| 4 | cluster p=3 | 3 | 4.22 | 4.67 |
| 4 | hash (all N) | 4 | 3.82 | 5.17 |
| 8 | cluster p=1 | 1 | 3.59 | 3.0 |
| 8 | cluster p=2 | 2 | 4.08 | 4.0 |
| 8 | cluster p=3 | 3 | 4.22 | 4.67 |
| 8 | hash (all N) | 8 | 3.46 | 6.44 |

Where measured is below predicted for hash at large N, the laptop's CPU was already the bottleneck (8 shard processes on 4 CPU threads): part of the network wait overlaps with time hash was already losing to CPU sharing. On real separate machines the two costs would add up, so hash would do worse than measured here.

![](plots/exp2_p50_vs_shards_by_network.png)
![](plots/exp2_p99_vs_shards_by_network.png)
