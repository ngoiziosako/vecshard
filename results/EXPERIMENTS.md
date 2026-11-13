# Follow-up experiments

Each experiment has its own folder under results/ (exp1_... to exp9_...), its own plots (file names start with the experiment number) and its own RESULTS.md.

# Experiment 1 - reruns of the odd results

## 1a. FAISS + PostgreSQL storage, 500K vectors, 2 shards, hash
Earlier, skewed queries reached only 286 QPS at 16 clients versus 695 for uniform. Rerun with each throughput point measured 3 times:

| workload | clients | before (1 run) | rerun median | rerun min-max |
|---|---|---|---|---|
| skewed | 1 | 245 | 218 | 200-277 |
| skewed | 4 | 441 | 615 | 606-622 |
| skewed | 16 | 286 | 679 | 677-688 |
| uniform | 1 | 263 | 293 | 269-298 |
| uniform | 4 | 664 | 628 | 584-646 |
| uniform | 16 | 695 | 676 | 633-694 |

Skewed 679 vs uniform 676 QPS at 16 clients. **The low skewed number was not reproduced in this rerun**, so use the rerun value. (One rerun cannot show what caused the earlier number.)

Latency (median of 3 runs):

| workload | recall | p50 | p99 |
|---|---|---|---|
| skewed | 0.989 | 3.382 | 6.891 |
| uniform | 0.986 | 3.12 | 7.185 |

## 1b. pgvector inside PostgreSQL, 100K vectors, 2 shards, hash
Index build: before **220 s**, rerun **86 s** (the other three builds in the original run took 57-81 s).

Tail latency (p99, ms) for each of the 3 repeats:

| workload | p99 before (3 runs) | p99 rerun (3 runs) | p50 rerun | recall |
|---|---|---|---|---|
| skewed | 10.1, 15.5, 10.4 | 10.4, 12.1, 11.5 | 5.50 | 0.988 |
| uniform | 49.9, 10.6, 31.0 | 9.3, 9.1, 10.5 | 5.34 | 0.990 |


# Experiment 2 - simulated network delay

Every shard call waits before answering: *no delay*; *steady* (+2 ms every call); *busy* (+1 ms plus a random wait averaging 2 ms - most calls quick, a few slow). 100K MS MARCO vectors, FAISS search + PostgreSQL storage, uniform queries. Latency and recall: median of 3 runs. Throughput: one measurement per setting.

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

For reference, the 'slowest of N' rule: with a random wait averaging 2 ms per call, the slowest of N calls averages about 2 x (1 + 1/2 + ... + 1/N) ms extra - N=2: 3.0 ms, N=4: 4.2 ms, N=8: 5.4 ms. Hash always waits for the slowest of N; cluster p=1 waits for one call. The check below shows this rule over-predicts what was measured.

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

**The formula over-predicts for hash**: measured extra latency is well below predicted at 4 and 8 shards. Without any delay, latency on this laptop already grows about linearly with the number of shards asked, which fits shards sharing 4 CPU threads (and a fixed cost per shard call) rather than waiting for one slow shard. So 'waiting for the slowest shard' is one possible mechanism here, not a confirmed explanation of why hash is slower; separating the two needs separate machines.

![](exp2_network_delay/plots/exp2_p50_vs_shards_by_network.png)
![](exp2_network_delay/plots/exp2_p99_vs_shards_by_network.png)


# Experiment 3 - eight shards

2, 4 and 8 shards on 100K MS MARCO vectors, FAISS search + PostgreSQL storage. Latency and recall: median of 3 runs. Throughput: one measurement per setting. The laptop has 4 CPU threads, so at N=8 two shards share each thread: treat the 8-shard latency as pessimistic.

Uniform queries:

| N | variant | recall | p50 ms | p99 ms | shards asked | KB/query | qps@16 |
|---|---|---|---|---|---|---|---|
| 2 | cluster p=1 | 0.775 | 2.05 | 2.97 | 1.0 | 1.6 | 1350 |
| 2 | cluster p=2 | 0.988 | 3.2 | 5.19 | 2.0 | 3.2 | 801 |
| 2 | hash (all N) | 0.989 | 2.86 | 5.11 | 2.0 | 3.2 | 866 |
| 4 | cluster p=1 | 0.673 | 2.14 | 3.36 | 1.0 | 1.6 | 1250 |
| 4 | cluster p=2 | 0.843 | 3.4 | 5.89 | 2.0 | 3.2 | 719 |
| 4 | cluster p=3 | 0.941 | 4.34 | 6.6 | 3.0 | 4.7 | 510 |
| 4 | cluster p=4 | 0.992 | 5.89 | 8.31 | 4.0 | 6.3 | 383 |
| 4 | hash (all N) | 0.992 | 5.67 | 8.98 | 4.0 | 6.3 | 378 |
| 8 | cluster p=1 | 0.611 | 2.21 | 3.3 | 1.0 | 1.6 | 1206 |
| 8 | cluster p=2 | 0.763 | 3.04 | 5.42 | 2.0 | 3.2 | 687 |
| 8 | cluster p=3 | 0.854 | 4.22 | 6.14 | 3.0 | 4.7 | 396 |
| 8 | cluster p=4 | 0.9 | 6.12 | 12.04 | 4.0 | 6.3 | 371 |
| 8 | hash (all N) | 0.996 | 11.1 | 16.07 | 8.0 | 12.7 | 190 |

After 20K new-topic vectors arrive (cluster probes p=2):

| N | strategy | size CV after batch 1 | size CV after all new data | biggest shard share | recall on new topics |
|---|---|---|---|---|---|
| 2 | cluster | 0.025 | 0.107 | 55.3% (even = 50.0%) | 0.995 |
| 2 | hash | 0.002 | 0.002 | 50.1% (even = 50.0%) | 0.999 |
| 4 | cluster | 0.02 | 0.071 | 27.4% (even = 25.0%) | 0.836 |
| 4 | hash | 0.006 | 0.005 | 25.2% (even = 25.0%) | 0.999 |
| 8 | cluster | 0.037 | 0.133 | 16.2% (even = 12.5%) | 0.787 |
| 8 | hash | 0.009 | 0.008 | 12.7% (even = 12.5%) | 0.999 |

![](exp3_eight_shards/plots/exp3_recall_vs_shards_asked.png)
![](exp3_eight_shards/plots/exp3_latency_and_qps_vs_shards.png)


# Experiment 4 - adaptive probing

Rule: ask the nearest shard first. Then also ask any other shard whose closest cluster centre is nearly as similar to the query as the 10th answer already found (within a margin m). Bigger m = a second round more often. Margins were picked on 500 held-out queries (scripts/calibrate_adaptive.py), not on the test queries. 100K vectors, uniform queries. Latency and recall: median of 3 runs. Throughput: one measurement per setting.

## Network: no delay

| N | variant | recall | avg shards asked | queries needing 2nd round | p50 ms | p99 ms | qps@16 |
|---|---|---|---|---|---|---|---|
| 4 | cluster p=1 | 0.673 | 1.0 | 0% | 2.22 | 3.26 | 1231 |
| 4 | adaptive m=0.1 | 0.687 | 1.03 | 3% | 2.08 | 4.88 | 1181 |
| 4 | adaptive m=0.15 | 0.732 | 1.17 | 14% | 2.02 | 6.4 | 1097 |
| 4 | adaptive m=0.2 | 0.789 | 1.41 | 28% | 2.07 | 6.54 | 941 |
| 4 | adaptive m=0.25 | 0.862 | 1.82 | 46% | 2.62 | 8.03 | 769 |
| 4 | cluster p=2 | 0.843 | 2.0 | 0% | 3.08 | 4.9 | 722 |
| 4 | adaptive m=0.3 | 0.914 | 2.27 | 61% | 3.91 | 8.03 | 629 |
| 4 | cluster p=3 | 0.941 | 3.0 | 0% | 4.33 | 7.15 | 504 |
| 4 | hash (all N) | 0.992 | 4.0 | 0% | 5.3 | 8.17 | 383 |
| 8 | cluster p=1 | 0.611 | 1.0 | 0% | 1.91 | 2.87 | 1194 |
| 8 | adaptive m=0.1 | 0.681 | 1.26 | 18% | 2.27 | 7.2 | 922 |
| 8 | adaptive m=0.15 | 0.758 | 1.7 | 36% | 2.29 | 9.21 | 736 |
| 8 | cluster p=2 | 0.763 | 2.0 | 0% | 3.03 | 4.98 | 673 |
| 8 | adaptive m=0.2 | 0.834 | 2.34 | 52% | 3.6 | 11.02 | 562 |
| 8 | cluster p=3 | 0.854 | 3.0 | 0% | 4.43 | 7.94 | 438 |
| 8 | adaptive m=0.25 | 0.898 | 3.22 | 68% | 4.66 | 12.85 | 407 |
| 8 | adaptive m=0.3 | 0.934 | 4.19 | 78% | 6.51 | 14.18 | 346 |
| 8 | hash (all N) | 0.996 | 8.0 | 0% | 10.97 | 15.62 | 193 |

Adaptive vs fixed probing at equal cost (fixed recall interpolated between p values):

- N=4, m=0.1: 1.03 shards/query, recall 0.687 vs 0.679 for fixed probing at the same cost (+0.009)
- N=4, m=0.15: 1.17 shards/query, recall 0.733 vs 0.701 for fixed probing at the same cost (+0.031)
- N=4, m=0.2: 1.41 shards/query, recall 0.789 vs 0.743 for fixed probing at the same cost (+0.047)
- N=4, m=0.25: 1.82 shards/query, recall 0.862 vs 0.813 for fixed probing at the same cost (+0.049)
- N=4, m=0.3: 2.27 shards/query, recall 0.914 vs 0.870 for fixed probing at the same cost (+0.045)
- N=8, m=0.1: 1.26 shards/query, recall 0.681 vs 0.650 for fixed probing at the same cost (+0.030)
- N=8, m=0.15: 1.70 shards/query, recall 0.758 vs 0.717 for fixed probing at the same cost (+0.041)
- N=8, m=0.2: 2.34 shards/query, recall 0.834 vs 0.794 for fixed probing at the same cost (+0.040)

The price of the second round - queries that need it wait for two trips, so the tail (p99) grows. Compared with the cheapest fixed setting that reaches at least the same recall:

- N=4, m=0.1: recall 0.687, p99 4.9 ms; cluster p=2 gets recall 0.843 with p99 4.9 ms but asks 2 shards vs 1.03
- N=4, m=0.15: recall 0.733, p99 6.4 ms; cluster p=2 gets recall 0.843 with p99 4.9 ms but asks 2 shards vs 1.17
- N=4, m=0.2: recall 0.789, p99 6.5 ms; cluster p=2 gets recall 0.843 with p99 4.9 ms but asks 2 shards vs 1.41
- N=4, m=0.25: recall 0.862, p99 8.0 ms; cluster p=3 gets recall 0.941 with p99 7.2 ms but asks 3 shards vs 1.82
- N=4, m=0.3: recall 0.914, p99 8.0 ms; cluster p=3 gets recall 0.941 with p99 7.2 ms but asks 3 shards vs 2.27
- N=8, m=0.1: recall 0.681, p99 7.2 ms; cluster p=2 gets recall 0.763 with p99 5.0 ms but asks 2 shards vs 1.26
- N=8, m=0.15: recall 0.758, p99 9.2 ms; cluster p=2 gets recall 0.763 with p99 5.0 ms but asks 2 shards vs 1.70
- N=8, m=0.2: recall 0.834, p99 11.0 ms; cluster p=3 gets recall 0.854 with p99 7.9 ms but asks 3 shards vs 2.34

## Network: busy (+1 ms, random avg 2 ms)

| N | variant | recall | avg shards asked | queries needing 2nd round | p50 ms | p99 ms | qps@16 |
|---|---|---|---|---|---|---|---|
| 4 | cluster p=1 | 0.673 | 1.0 | 0% | 5.11 | 12.85 | 1355 |
| 4 | adaptive m=0.1 | 0.687 | 1.03 | 3% | 5.18 | 14.77 | 1252 |
| 4 | adaptive m=0.15 | 0.732 | 1.17 | 14% | 5.43 | 17.34 | 1217 |
| 4 | adaptive m=0.2 | 0.789 | 1.41 | 28% | 6.19 | 19.44 | 1051 |
| 4 | adaptive m=0.25 | 0.862 | 1.82 | 46% | 8.39 | 21.48 | 830 |
| 4 | cluster p=2 | 0.843 | 2.0 | 0% | 6.97 | 15.33 | 746 |
| 4 | adaptive m=0.3 | 0.914 | 2.27 | 61% | 10.05 | 21.49 | 681 |
| 4 | cluster p=3 | 0.941 | 3.0 | 0% | 8.28 | 16.43 | 536 |
| 4 | hash (all N) | 0.992 | 4.0 | 0% | 8.92 | 17.32 | 388 |
| 8 | cluster p=1 | 0.611 | 1.0 | 0% | 4.99 | 12.45 | 1282 |
| 8 | adaptive m=0.1 | 0.681 | 1.26 | 18% | 5.61 | 18.57 | 1033 |
| 8 | adaptive m=0.15 | 0.758 | 1.7 | 36% | 6.87 | 20.63 | 785 |
| 8 | cluster p=2 | 0.763 | 2.0 | 0% | 6.82 | 15.03 | 735 |
| 8 | adaptive m=0.2 | 0.834 | 2.34 | 52% | 9.01 | 23.3 | 547 |
| 8 | cluster p=3 | 0.854 | 3.0 | 0% | 8.2 | 17.18 | 526 |
| 8 | adaptive m=0.25 | 0.898 | 3.22 | 68% | 11.5 | 25.55 | 477 |
| 8 | adaptive m=0.3 | 0.934 | 4.19 | 78% | 13.69 | 28.99 | 372 |
| 8 | hash (all N) | 0.996 | 8.0 | 0% | 14.26 | 23.23 | 186 |

Adaptive vs fixed probing at equal cost (fixed recall interpolated between p values):

- N=4, m=0.1: 1.03 shards/query, recall 0.687 vs 0.679 for fixed probing at the same cost (+0.009)
- N=4, m=0.15: 1.17 shards/query, recall 0.733 vs 0.701 for fixed probing at the same cost (+0.031)
- N=4, m=0.2: 1.41 shards/query, recall 0.789 vs 0.743 for fixed probing at the same cost (+0.047)
- N=4, m=0.25: 1.82 shards/query, recall 0.862 vs 0.813 for fixed probing at the same cost (+0.049)
- N=4, m=0.3: 2.27 shards/query, recall 0.914 vs 0.870 for fixed probing at the same cost (+0.045)
- N=8, m=0.1: 1.26 shards/query, recall 0.681 vs 0.650 for fixed probing at the same cost (+0.030)
- N=8, m=0.15: 1.70 shards/query, recall 0.758 vs 0.717 for fixed probing at the same cost (+0.041)
- N=8, m=0.2: 2.34 shards/query, recall 0.834 vs 0.794 for fixed probing at the same cost (+0.040)

The price of the second round - queries that need it wait for two trips, so the tail (p99) grows. Compared with the cheapest fixed setting that reaches at least the same recall:

- N=4, m=0.1: recall 0.687, p99 14.8 ms; cluster p=2 gets recall 0.843 with p99 15.3 ms but asks 2 shards vs 1.03
- N=4, m=0.15: recall 0.733, p99 17.3 ms; cluster p=2 gets recall 0.843 with p99 15.3 ms but asks 2 shards vs 1.17
- N=4, m=0.2: recall 0.789, p99 19.4 ms; cluster p=2 gets recall 0.843 with p99 15.3 ms but asks 2 shards vs 1.41
- N=4, m=0.25: recall 0.862, p99 21.5 ms; cluster p=3 gets recall 0.941 with p99 16.4 ms but asks 3 shards vs 1.82
- N=4, m=0.3: recall 0.914, p99 21.5 ms; cluster p=3 gets recall 0.941 with p99 16.4 ms but asks 3 shards vs 2.27
- N=8, m=0.1: recall 0.681, p99 18.6 ms; cluster p=2 gets recall 0.763 with p99 15.0 ms but asks 2 shards vs 1.26
- N=8, m=0.15: recall 0.758, p99 20.6 ms; cluster p=2 gets recall 0.763 with p99 15.0 ms but asks 2 shards vs 1.70
- N=8, m=0.2: recall 0.834, p99 23.3 ms; cluster p=3 gets recall 0.854 with p99 17.2 ms but asks 3 shards vs 2.34

![](exp4_adaptive_probing/plots/exp4_recall_vs_cost_nodelay.png)
![](exp4_adaptive_probing/plots/exp4_recall_vs_cost_busynet.png)


# Experiment 5 - re-clustering after new topics arrive

100K MS MARCO vectors loaded, then 20K new-topic (TREC-COVID) vectors streamed in. Then: keep the old clusters (*none*), learn extra clusters from the recent data only (*incremental*), or redo k-means on everything (*full*). Rebuild time is an upper bound: every shard is emptied and reloaded (HNSW cannot delete cheaply); a production system would copy only the moved vectors.

| N | strategy | method | p | size CV | biggest shard | recall normal | recall new topic | p50 ms | k-means s | vectors moved | moved | MB moved | rebuild s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 4 | cluster | none | 1 | 0.071 | 27.4% | 0.661 | 0.597 | 2.41 | 0.0 | 0 | 0.0% | 0.0 | 0.0 |
| 4 | cluster | none | 2 | 0.071 | 27.4% | 0.849 | 0.836 | 3.61 | 0.0 | 0 | 0.0% | 0.0 | 0.0 |
| 4 | cluster | incremental | 1 | 0.037 | 26.5% | 0.649 | 0.743 | 2.08 | 1.2 | 11,992 | 10.0% | 18.4 | 45.6 |
| 4 | cluster | incremental | 2 | 0.037 | 26.5% | 0.844 | 0.917 | 3.24 | 1.2 | 11,992 | 10.0% | 18.4 | 45.6 |
| 4 | cluster | full | 1 | 0.008 | 25.2% | 0.64 | 0.699 | 1.96 | 4.2 | 88,853 | 74.2% | 136.5 | 42.5 |
| 4 | cluster | full | 2 | 0.008 | 25.2% | 0.836 | 0.914 | 3.09 | 4.2 | 88,853 | 74.2% | 136.5 | 42.5 |
| 4 | hash | none | 4 | 0.005 | 25.2% | 0.991 | 0.999 | 5.0 | 0.0 | 0 | 0.0% | 0.0 | 0.0 |
| 8 | cluster | none | 1 | 0.133 | 16.2% | 0.617 | 0.556 | 1.92 | 0.0 | 0 | 0.0% | 0.0 | 0.0 |
| 8 | cluster | none | 2 | 0.133 | 16.2% | 0.776 | 0.787 | 3.05 | 0.0 | 0 | 0.0% | 0.0 | 0.0 |
| 8 | cluster | incremental | 1 | 0.03 | 13.0% | 0.612 | 0.67 | 2.24 | 1.4 | 16,046 | 13.4% | 24.6 | 32.8 |
| 8 | cluster | incremental | 2 | 0.03 | 13.0% | 0.769 | 0.84 | 3.47 | 1.4 | 16,046 | 13.4% | 24.6 | 32.8 |
| 8 | cluster | full | 1 | 0.005 | 12.6% | 0.579 | 0.667 | 2.26 | 8.4 | 107,761 | 90.0% | 165.5 | 33.9 |
| 8 | cluster | full | 2 | 0.005 | 12.6% | 0.763 | 0.863 | 3.2 | 8.4 | 107,761 | 90.0% | 165.5 | 33.9 |
| 8 | hash | none | 8 | 0.008 | 12.7% | 0.996 | 0.999 | 10.41 | 0.0 | 0 | 0.0% | 0.0 | 0.0 |

**Key findings:**

- N=4 (p=2): *incremental* lifts new-topic recall 0.836 -> 0.917 and evens the shards (CV 0.071 -> 0.037) by moving 10% of all vectors (18 MB), k-means 1.2 s; *full* lifts new-topic recall 0.836 -> 0.914 and evens the shards (CV 0.071 -> 0.008) by moving 74% of all vectors (136 MB), k-means 4.2 s.
- N=8 (p=2): *incremental* lifts new-topic recall 0.787 -> 0.840 and evens the shards (CV 0.133 -> 0.030) by moving 13% of all vectors (25 MB), k-means 1.4 s; *full* lifts new-topic recall 0.787 -> 0.863 and evens the shards (CV 0.133 -> 0.005) by moving 90% of all vectors (166 MB), k-means 8.4 s.
- Recall on the *old* (normal) queries stays about the same with either method, and hash needs none of this - its balance and recall are unaffected by new topics. The price hash pays instead is asking every shard on every query.

![](exp5_recluster/plots/exp5_recluster_benefit.png)
![](exp5_recluster/plots/exp5_recluster_cost.png)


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


# Experiment 8: fair comparison at equal recall

**Question.** Earlier results compared strategies at *different* quality: hash found 99% of the true neighbours, cluster p=1 about 67%. Which strategy is really faster when both must reach the same recall? And can storing border vectors twice (boundary replication) fix cluster's low recall at p=1?

**Three fixes in this experiment.**
1. Hash gets its own speed-vs-quality curve: HNSW efSearch 16, 32, 64, 128 (before: 64 only).
2. Boundary replication: the 10% or 20% of vectors closest to a border between two shards are also stored on the second shard. Queries are routed exactly as before.
3. 5 repeats of 1,000 queries and 3 repeats of every throughput point, reported with 95% confidence intervals.

**Setup.** 100K MS MARCO vectors, FAISS HNSW per shard + PostgreSQL storage, 2/4/8 shards on the laptop (8 shards share 4 CPU threads, so treat 8 as pessimistic), uniform queries, throughput at 1/4/16 client threads (the table uses 16). Cluster: p = 1..4 at efSearch 64.

**Analysis version 3 (22 Oct).** The numbers below were recomputed with the corrected method (see the note below and PROJECT_LOG section 17). The measurements themselves are unchanged. Known limits of this experiment, fixed in Experiment 9: all hash runs happened before all cluster runs, one k-means layout only, cluster only at efSearch 64 and p <= 4. Because of the first one, no significance test between the strategies is made here; treat these results as preliminary and use Experiment 9.

**How to read this (analysis version 3).** Throughput is first made non-increasing in efSearch and p for each strategy (doing more work cannot be faster; the rest is noise). The comparison table reads each strategy's best recall-vs-speed curve at exactly the target, interpolating the time per query. ">=" means even the cheapest tested setting is above the target, so its value is a lower bound; a ratio then gets "<=" or ">=", and "?" when both sides are lower bounds. The measured-settings table is descriptive only: it often compares hash at a recall well above the target.

## What the numbers say

- **2 shards, recall exactly 0.90:** hash at least 857 QPS (its cheapest setting is already above the target); cluster <= 0.93x hash; cluster+rep10% <= 1.00x hash; cluster+rep20% <= 1.09x hash. No significance test: every hash run happened before every cluster run, so timing drift cannot be told apart from a strategy difference (see Experiment 9).
- **2 shards, recall exactly 0.95:** hash 809 QPS; cluster 0.86x hash; cluster+rep10% 0.90x hash; cluster+rep20% 0.94x hash. No significance test: every hash run happened before every cluster run, so timing drift cannot be told apart from a strategy difference (see Experiment 9).
- **2 shards, recall exactly 0.97:** hash 756 QPS; cluster 0.88x hash; cluster+rep10% 0.91x hash; cluster+rep20% 0.93x hash. No significance test: every hash run happened before every cluster run, so timing drift cannot be told apart from a strategy difference (see Experiment 9).
- **2 shards, p=1, rep10%:** recall 0.783 -> 0.822 (+0.039) for 1.10x storage; QPS 1,186 -> 1,206.
- **2 shards, p=1, rep20%:** recall 0.783 -> 0.853 (+0.070) for 1.20x storage; QPS 1,186 -> 1,183.
- **4 shards, recall exactly 0.90:** hash at least 424 QPS (its cheapest setting is already above the target); cluster <= 1.17x hash; cluster+rep10% <= 1.31x hash; cluster+rep20% <= 1.44x hash. No significance test: every hash run happened before every cluster run, so timing drift cannot be told apart from a strategy difference (see Experiment 9).
- **4 shards, recall exactly 0.95:** hash 416 QPS; cluster 1.04x hash; cluster+rep10% 1.09x hash; cluster+rep20% 1.13x hash. No significance test: every hash run happened before every cluster run, so timing drift cannot be told apart from a strategy difference (see Experiment 9).
- **4 shards, recall exactly 0.97:** hash 368 QPS; cluster 1.06x hash; cluster+rep10% 1.08x hash; cluster+rep20% 1.10x hash. No significance test: every hash run happened before every cluster run, so timing drift cannot be told apart from a strategy difference (see Experiment 9).
- **4 shards, p=1, rep10%:** recall 0.669 -> 0.702 (+0.032) for 1.10x storage; QPS 1,189 -> 1,158.
- **4 shards, p=1, rep20%:** recall 0.669 -> 0.730 (+0.061) for 1.20x storage; QPS 1,189 -> 1,146.
- **8 shards, recall exactly 0.90:** hash at least 206 QPS (its cheapest setting is already above the target); cluster <= 1.54x hash; cluster+rep10% <= 1.74x hash; cluster+rep20% <= 1.91x hash. No significance test: every hash run happened before every cluster run, so timing drift cannot be told apart from a strategy difference (see Experiment 9).
- **8 shards, recall exactly 0.95:** hash at least 206 QPS (its cheapest setting is already above the target); cluster does not reach it (p up to 4); cluster+rep10% does not reach it (p up to 4); cluster+rep20% does not reach it (p up to 4). No significance test: every hash run happened before every cluster run, so timing drift cannot be told apart from a strategy difference (see Experiment 9).
- **8 shards, recall exactly 0.97:** hash 198 QPS; cluster does not reach it (p up to 4); cluster+rep10% does not reach it (p up to 4); cluster+rep20% does not reach it (p up to 4). No significance test: every hash run happened before every cluster run, so timing drift cannot be told apart from a strategy difference (see Experiment 9).
- **8 shards, p=1, rep10%:** recall 0.607 -> 0.633 (+0.026) for 1.10x storage; QPS 1,115 -> 1,052.
- **8 shards, p=1, rep20%:** recall 0.607 -> 0.657 (+0.050) for 1.20x storage; QPS 1,115 -> 1,098.

## Throughput at exactly the target recall

Each cell: queries per second on that strategy's best recall-vs-speed curve at exactly the target, and the ratio to hash at the same recall.

| N | target | hash | cluster | cluster+rep10% | cluster+rep20% |
|---|---|---|---|---|---|
| 2 | 0.80 | >= 857 | 1,108 (<= 1.29x hash) | >= 1,206 (?x hash, both are lower bounds) | >= 1,183 (?x hash, both are lower bounds) |
| 2 | 0.90 | >= 857 | 796 (<= 0.93x hash) | 861 (<= 1.00x hash) | 931 (<= 1.09x hash) |
| 2 | 0.95 | 809 | 698 (0.86x hash) | 728 (0.90x hash) | 758 (0.94x hash) |
| 2 | 0.99 | 706 | not reached | not reached | not reached |
| 4 | 0.80 | >= 424 | 655 (<= 1.55x hash) | 779 (<= 1.84x hash) | 857 (<= 2.02x hash) |
| 4 | 0.90 | >= 424 | 496 (<= 1.17x hash) | 553 (<= 1.31x hash) | 610 (<= 1.44x hash) |
| 4 | 0.95 | 416 | 434 (1.04x hash) | 456 (1.09x hash) | 470 (1.13x hash) |
| 4 | 0.99 | 349 | 354 (1.01x hash) | 347 (0.99x hash) | 330 (0.95x hash) |
| 8 | 0.80 | >= 206 | 494 (<= 2.40x hash) | 560 (<= 2.72x hash) | 594 (<= 2.88x hash) |
| 8 | 0.90 | >= 206 | 318 (<= 1.54x hash) | 357 (<= 1.74x hash) | 393 (<= 1.91x hash) |
| 8 | 0.95 | >= 206 | not reached | not reached | not reached |
| 8 | 0.99 | 180 | not reached | not reached | not reached |

![Recall vs throughput](exp8_fair_comparison/plots/exp8_recall_vs_qps.png)

Points further right find more true neighbours; points higher serve more queries per second. Each line is a strategy's best curve; points are measured settings with 95% error bars (faint when another setting of the same strategy beats them on both axes). Dotted lines mark recall 0.90 and 0.95. Only hash and plain cluster points on the curve are labelled.

## Descriptive: fastest measured setting that reaches each target

The fastest measured setting whose average recall reaches the target, the recall it actually achieved, and its throughput relative to hash's fastest such setting. Not a fair comparison on its own: hash is often well above the target.

| N | target | hash | cluster | cluster+rep10% | cluster+rep20% |
|---|---|---|---|---|---|
| 2 | >= 0.80 | ef=16: 857 QPS (recall 0.934) | p=2: 640 QPS (recall 0.987), 0.75x hash | p=1: 1,206 QPS (recall 0.822), 1.41x hash | p=1: 1,183 QPS (recall 0.853), 1.38x hash |
| 2 | >= 0.90 | ef=16: 857 QPS (recall 0.934) | p=2: 640 QPS (recall 0.987), 0.75x hash | p=2: 652 QPS (recall 0.988), 0.76x hash | p=2: 664 QPS (recall 0.988), 0.77x hash |
| 2 | >= 0.95 | ef=64: 759 QPS (recall 0.988) | p=2: 640 QPS (recall 0.987), 0.84x hash | p=2: 652 QPS (recall 0.988), 0.86x hash | p=2: 664 QPS (recall 0.988), 0.87x hash |
| 2 | >= 0.99 | ef=128: 631 QPS (recall 0.994) | not reached | not reached | not reached |
| 4 | >= 0.80 | ef=16: 424 QPS (recall 0.947) | p=2: 560 QPS (recall 0.849), 1.32x hash | p=2: 629 QPS (recall 0.872), 1.49x hash | p=2: 643 QPS (recall 0.891), 1.52x hash |
| 4 | >= 0.90 | ef=16: 424 QPS (recall 0.947) | p=3: 452 QPS (recall 0.943), 1.07x hash | p=3: 450 QPS (recall 0.954), 1.06x hash | p=3: 445 QPS (recall 0.962), 1.05x hash |
| 4 | >= 0.95 | ef=64: 355 QPS (recall 0.994) | p=4: 351 QPS (recall 0.992), 0.99x hash | p=3: 450 QPS (recall 0.954), 1.27x hash | p=3: 445 QPS (recall 0.962), 1.25x hash |
| 4 | >= 0.99 | ef=64: 355 QPS (recall 0.994) | p=4: 351 QPS (recall 0.992), 0.99x hash | p=4: 340 QPS (recall 0.993), 0.96x hash | p=4: 320 QPS (recall 0.994), 0.90x hash |
| 8 | >= 0.80 | ef=16: 206 QPS (recall 0.961) | p=3: 377 QPS (recall 0.857), 1.83x hash | p=3: 400 QPS (recall 0.874), 1.94x hash | p=2: 575 QPS (recall 0.810), 2.80x hash |
| 8 | >= 0.90 | ef=16: 206 QPS (recall 0.961) | p=4: 311 QPS (recall 0.906), 1.51x hash | p=4: 334 QPS (recall 0.917), 1.62x hash | p=4: 321 QPS (recall 0.931), 1.56x hash |
| 8 | >= 0.95 | ef=16: 206 QPS (recall 0.961) | not reached | not reached | not reached |
| 8 | >= 0.99 | ef=64: 171 QPS (recall 0.997) | not reached | not reached | not reached |

## Every setting with 95% confidence intervals

| N | family | setting | recall@10 [95% CI] | p50 ms [95% CI] | p99 ms [95% CI] | QPS [95% CI] | shards asked | stored copies | runs | queries |
|---|---|---|---|---|---|---|---|---|---|---|
| 2 | hash | ef=16 | 0.934 [0.926, 0.942] | 2.48 [2.46, 2.49] | 4.95 [4.68, 5.22] | 857 [642, 1073] | 2.0 | 1.0 | 5 | 997 |
| 2 | hash | ef=32 | 0.970 [0.964, 0.975] | 2.76 [2.64, 2.87] | 5.81 [4.97, 6.66] | 753 [484, 1022] | 2.0 | 1.0 | 5 | 997 |
| 2 | hash | ef=64 | 0.988 [0.985, 0.991] | 2.96 [2.81, 3.12] | 6.47 [5.12, 7.82] | 759 [717, 801] | 2.0 | 1.0 | 5 | 997 |
| 2 | hash | ef=128 | 0.994 [0.992, 0.996] | 3.36 [3.19, 3.53] | 8.18 [2.21, 14.15] | 631 [625, 638] | 2.0 | 1.0 | 5 | 997 |
| 2 | cluster | p=1 | 0.783 [0.767, 0.799] | 2.12 [2.07, 2.17] | 4.54 [3.82, 5.26] | 1186 [947, 1425] | 1.0 | 1.0 | 5 | 997 |
| 2 | cluster | p=2 | 0.987 [0.984, 0.990] | 3.33 [3.24, 3.43] | 7.30 [5.78, 8.82] | 640 [568, 711] | 2.0 | 1.0 | 5 | 997 |
| 2 | cluster+rep10% | p=1 | 0.822 [0.807, 0.836] | 2.12 [2.09, 2.15] | 4.14 [3.90, 4.39] | 1206 [1166, 1246] | 1.0 | 1.1 | 5 | 997 |
| 2 | cluster+rep10% | p=2 | 0.988 [0.985, 0.990] | 3.35 [3.13, 3.58] | 6.52 [5.62, 7.42] | 652 [613, 691] | 2.0 | 1.1 | 5 | 997 |
| 2 | cluster+rep20% | p=1 | 0.853 [0.840, 0.866] | 2.18 [2.06, 2.30] | 7.74 [0.00, 17.41] | 1183 [1056, 1309] | 1.0 | 1.2 | 5 | 997 |
| 2 | cluster+rep20% | p=2 | 0.988 [0.985, 0.991] | 3.31 [3.26, 3.36] | 6.52 [5.67, 7.37] | 664 [635, 693] | 2.0 | 1.2 | 5 | 997 |
| 4 | hash | ef=16 | 0.947 [0.941, 0.954] | 4.90 [4.64, 5.15] | 10.01 [8.37, 11.65] | 424 [385, 462] | 4.0 | 1.0 | 5 | 997 |
| 4 | hash | ef=32 | 0.979 [0.975, 0.983] | 4.79 [4.43, 5.15] | 8.89 [6.38, 11.39] | 344 [276, 412] | 4.0 | 1.0 | 5 | 997 |
| 4 | hash | ef=64 | 0.994 [0.992, 0.995] | 5.56 [4.87, 6.25] | 10.75 [7.02, 14.49] | 355 [333, 376] | 4.0 | 1.0 | 5 | 997 |
| 4 | hash | ef=128 | 0.998 [0.998, 0.999] | 5.67 [5.52, 5.82] | 9.70 [8.73, 10.66] | 271 [190, 352] | 4.0 | 1.0 | 5 | 997 |
| 4 | cluster | p=1 | 0.669 [0.651, 0.686] | 2.19 [1.99, 2.39] | 4.34 [3.98, 4.70] | 1189 [1129, 1249] | 1.0 | 1.0 | 5 | 997 |
| 4 | cluster | p=2 | 0.849 [0.836, 0.862] | 3.47 [3.22, 3.71] | 8.40 [6.00, 10.80] | 560 [206, 915] | 2.0 | 1.0 | 5 | 997 |
| 4 | cluster | p=3 | 0.943 [0.935, 0.950] | 4.99 [4.57, 5.42] | 11.42 [4.56, 18.29] | 452 [435, 468] | 3.0 | 1.0 | 5 | 997 |
| 4 | cluster | p=4 | 0.992 [0.990, 0.994] | 5.88 [5.77, 6.00] | 9.96 [9.25, 10.68] | 351 [339, 362] | 4.0 | 1.0 | 5 | 997 |
| 4 | cluster+rep10% | p=1 | 0.702 [0.684, 0.718] | 2.19 [2.00, 2.38] | 4.35 [3.76, 4.95] | 1158 [1100, 1216] | 1.0 | 1.1 | 5 | 997 |
| 4 | cluster+rep10% | p=2 | 0.872 [0.860, 0.883] | 3.46 [3.16, 3.76] | 6.78 [5.69, 7.87] | 629 [532, 726] | 2.0 | 1.1 | 5 | 997 |
| 4 | cluster+rep10% | p=3 | 0.954 [0.948, 0.960] | 4.68 [4.42, 4.93] | 9.92 [6.80, 13.04] | 450 [437, 462] | 3.0 | 1.1 | 5 | 997 |
| 4 | cluster+rep10% | p=4 | 0.993 [0.991, 0.995] | 6.05 [5.77, 6.33] | 10.88 [7.38, 14.38] | 340 [324, 356] | 4.0 | 1.1 | 5 | 997 |
| 4 | cluster+rep20% | p=1 | 0.730 [0.714, 0.746] | 2.20 [2.06, 2.35] | 4.14 [3.70, 4.57] | 1146 [1049, 1243] | 1.0 | 1.2 | 5 | 997 |
| 4 | cluster+rep20% | p=2 | 0.891 [0.881, 0.902] | 3.30 [3.25, 3.34] | 6.19 [5.55, 6.82] | 643 [610, 677] | 2.0 | 1.2 | 5 | 997 |
| 4 | cluster+rep20% | p=3 | 0.962 [0.957, 0.968] | 4.85 [4.55, 5.15] | 8.67 [7.06, 10.28] | 445 [432, 457] | 3.0 | 1.2 | 5 | 997 |
| 4 | cluster+rep20% | p=4 | 0.994 [0.991, 0.995] | 5.98 [5.94, 6.02] | 10.25 [8.64, 11.86] | 320 [235, 405] | 4.0 | 1.2 | 5 | 997 |
| 8 | hash | ef=16 | 0.961 [0.956, 0.967] | 10.18 [9.87, 10.49] | 20.27 [13.23, 27.32] | 206 [195, 217] | 8.0 | 1.0 | 5 | 997 |
| 8 | hash | ef=32 | 0.987 [0.984, 0.989] | 9.51 [9.46, 9.56] | 13.83 [12.57, 15.09] | 186 [160, 211] | 8.0 | 1.0 | 5 | 997 |
| 8 | hash | ef=64 | 0.997 [0.995, 0.998] | 10.35 [9.96, 10.74] | 16.36 [14.75, 17.97] | 171 [165, 178] | 8.0 | 1.0 | 5 | 997 |
| 8 | hash | ef=128 | 0.999 [0.999, 1.000] | 11.53 [11.19, 11.87] | 23.42 [13.54, 33.30] | 142 [133, 151] | 8.0 | 1.0 | 5 | 997 |
| 8 | cluster | p=1 | 0.607 [0.588, 0.625] | 2.07 [1.97, 2.16] | 4.48 [4.18, 4.79] | 1115 [1061, 1169] | 1.0 | 1.0 | 5 | 997 |
| 8 | cluster | p=2 | 0.766 [0.751, 0.781] | 3.19 [3.13, 3.25] | 6.28 [5.76, 6.79] | 603 [550, 656] | 2.0 | 1.0 | 5 | 997 |
| 8 | cluster | p=3 | 0.857 [0.846, 0.869] | 4.56 [4.32, 4.81] | 8.46 [7.72, 9.20] | 377 [169, 585] | 3.0 | 1.0 | 5 | 997 |
| 8 | cluster | p=4 | 0.906 [0.896, 0.916] | 5.87 [5.67, 6.07] | 10.27 [8.89, 11.65] | 311 [267, 355] | 4.0 | 1.0 | 5 | 997 |
| 8 | cluster+rep10% | p=1 | 0.633 [0.615, 0.651] | 2.24 [2.09, 2.39] | 5.46 [3.15, 7.76] | 1052 [953, 1151] | 1.0 | 1.1 | 5 | 997 |
| 8 | cluster+rep10% | p=2 | 0.791 [0.776, 0.805] | 3.40 [3.14, 3.66] | 6.66 [6.36, 6.96] | 590 [537, 643] | 2.0 | 1.1 | 5 | 997 |
| 8 | cluster+rep10% | p=3 | 0.874 [0.863, 0.885] | 5.37 [5.06, 5.67] | 13.24 [6.38, 20.10] | 400 [282, 518] | 3.0 | 1.1 | 5 | 997 |
| 8 | cluster+rep10% | p=4 | 0.917 [0.908, 0.926] | 6.68 [5.35, 8.01] | 18.61 [3.50, 33.73] | 334 [328, 340] | 4.0 | 1.1 | 5 | 997 |
| 8 | cluster+rep20% | p=1 | 0.657 [0.638, 0.675] | 2.22 [2.08, 2.36] | 4.59 [4.08, 5.09] | 1098 [1057, 1140] | 1.0 | 1.2 | 5 | 997 |
| 8 | cluster+rep20% | p=2 | 0.810 [0.797, 0.823] | 3.21 [3.14, 3.28] | 6.58 [5.59, 7.57] | 575 [514, 637] | 2.0 | 1.2 | 5 | 997 |
| 8 | cluster+rep20% | p=3 | 0.891 [0.880, 0.901] | 4.64 [4.51, 4.77] | 9.00 [8.32, 9.67] | 421 [396, 446] | 3.0 | 1.2 | 5 | 997 |
| 8 | cluster+rep20% | p=4 | 0.931 [0.923, 0.939] | 6.11 [5.77, 6.45] | 11.79 [9.08, 14.50] | 321 [302, 340] | 4.0 | 1.2 | 5 | 997 |

## The same equal-recall view on the earlier runs

Hash has a single setting here (efSearch 64), so its row is one point, and its value at any lower target is only a lower bound.

### laptop, Experiment 3 (3 repeats)

| N | target | hash | cluster |
|---|---|---|---|
| 2 | 0.80 | >= 866 | 1,270 (<= 1.47x hash) |
| 2 | 0.90 | >= 866 | 967 (<= 1.12x hash) |
| 2 | 0.95 | >= 866 | 864 (<= 1.00x hash) |
| 2 | 0.99 | not reached | not reached |
| 4 | 0.80 | >= 378 | 813 (<= 2.15x hash) |
| 4 | 0.90 | >= 378 | 587 (<= 1.55x hash) |
| 4 | 0.95 | >= 378 | 486 (<= 1.28x hash) |
| 4 | 0.99 | >= 378 | 388 (<= 1.02x hash) |
| 8 | 0.80 | >= 190 | 535 (<= 2.82x hash) |
| 8 | 0.90 | >= 190 | 373 (<= 1.97x hash) |
| 8 | 0.95 | >= 190 | not reached |
| 8 | 0.99 | >= 190 | not reached |

- **2 shards, recall exactly 0.90:** hash at least 866 QPS (its cheapest setting is already above the target); cluster <= 1.12x hash. No significance test: hash was measured at one setting only and the runs were not interleaved.
- **2 shards, recall exactly 0.95:** hash at least 866 QPS (its cheapest setting is already above the target); cluster <= 1.00x hash. No significance test: hash was measured at one setting only and the runs were not interleaved.
- **2 shards, recall exactly 0.97:** hash at least 866 QPS (its cheapest setting is already above the target); cluster <= 0.96x hash. No significance test: hash was measured at one setting only and the runs were not interleaved.
- **4 shards, recall exactly 0.90:** hash at least 378 QPS (its cheapest setting is already above the target); cluster <= 1.55x hash. No significance test: hash was measured at one setting only and the runs were not interleaved.
- **4 shards, recall exactly 0.95:** hash at least 378 QPS (its cheapest setting is already above the target); cluster <= 1.28x hash. No significance test: hash was measured at one setting only and the runs were not interleaved.
- **4 shards, recall exactly 0.97:** hash at least 378 QPS (its cheapest setting is already above the target); cluster <= 1.14x hash. No significance test: hash was measured at one setting only and the runs were not interleaved.
- **8 shards, recall exactly 0.90:** hash at least 190 QPS (its cheapest setting is already above the target); cluster <= 1.97x hash. No significance test: hash was measured at one setting only and the runs were not interleaved.
- **8 shards, recall exactly 0.95:** hash at least 190 QPS (its cheapest setting is already above the target); cluster does not reach it (p up to 4). No significance test: hash was measured at one setting only and the runs were not interleaved.
- **8 shards, recall exactly 0.97:** hash at least 190 QPS (its cheapest setting is already above the target); cluster does not reach it (p up to 4). No significance test: hash was measured at one setting only and the runs were not interleaved.

![laptop, Experiment 3 (3 repeats)](exp8_fair_comparison/plots/exp8_earlier_exp3_eight_shards.png)


# Experiment 9: careful rerun of the fair comparison

**Question.** The same as Experiment 8 - at the SAME recall, is clustering faster than hash? - measured more carefully, so the answer is reliable.

**What is different from Experiment 8.**
1. Run order: 3 rounds; inside each round the six blocks (hash / cluster on 2, 4, 8 shards) run in a random order, so a slowdown of the laptop cannot favour one strategy.
2. Layout variation: each round trains k-means with a different seed (42, 43, 44), so the intervals include the difference between equally valid layouts.
3. Cluster gets its own speed knob: efSearch 16 and 64 (hash: 16, 32, 64, 128).
4. Cluster may ask up to all N shards (p = 1..N), so "not reached" is a real result.
5. Boundary replication 0% and 20%.

**Setup.** 100K MS MARCO vectors, FAISS HNSW per shard + PostgreSQL storage, 2/4/8 shards on the laptop (8 shards share 4 CPU threads), uniform queries. Per setting: 6 latency runs of 1,000 queries (2 per round) and 3 throughput measurements at 16 clients (1 per round).

**How to read this (analysis version 3).** Throughput is first made non-increasing in efSearch and p for each strategy (doing more work cannot be faster; the rest is noise). The comparison table reads each strategy's best recall-vs-speed curve at exactly the target, interpolating the time per query. ">=" means even the cheapest tested setting is above the target, so its value is a lower bound; a ratio then gets "<=" or ">=", and "?" when both sides are lower bounds. The measured-settings table is descriptive only: it often compares hash at a recall well above the target.

**Rounds.** Each round used a fresh k-means layout and measured both strategies in a random order, so the round is the unit of repetition. Recall intervals include the variation between layouts; latency and QPS intervals use the round means. Strategies are compared round by round: each round gives one exact-target ratio. The primary comparisons, fixed in advance, are plain cluster vs hash at recall 0.95 and 0.97; "clearly" needs their Holm-corrected paired t-test (on log ratios) below 0.05 AND every round agreeing. Other lines (replication, recall 0.90) are exploratory, with uncorrected p-values. With 3 rounds only large, consistent differences can be shown. Hash does not depend on the k-means seed, so only its timing varies between rounds.

## What the numbers say

- **2 shards, recall exactly 0.90:** hash at least 617 QPS (its cheapest setting is already above the target); cluster <= 1.04x hash (rounds: 0.87, 1.01, 1.22; geometric mean 1.02x; one-sided paired test, uncorrected p = 0.584) - not shown to differ (hash is only a lower bound, so only a hash win could be shown); cluster+rep20% <= 1.03x hash (rounds: 0.98, 0.86, 1.26; geometric mean 1.02x; one-sided paired test, uncorrected p = 0.568) - not shown to differ (hash is only a lower bound, so only a hash win could be shown).
- **2 shards, recall exactly 0.95:** hash 617 QPS; cluster 0.90x hash (rounds: 0.81, 0.86, 1.10; geometric mean 0.91x; paired test, Holm-corrected p = 1.000) - **no clear difference**; cluster+rep20% 0.83x hash (rounds: 0.73, 0.73, 1.07; geometric mean 0.83x; paired test, uncorrected p = 0.284) - no clear difference.
- **2 shards, recall exactly 0.97:** hash 617 QPS; cluster 0.85x hash (rounds: 0.82, 0.78, 1.06; geometric mean 0.88x; paired test, Holm-corrected p = 1.000) - **no clear difference**; cluster+rep20% 0.76x hash (rounds: 0.60, 0.73, 1.04; geometric mean 0.77x; paired test, uncorrected p = 0.239) - no clear difference.
- **2 shards, p=1, rep20%:** recall 0.774 -> 0.848 (+0.073) for 1.20x storage; QPS 949 -> 872.
- **4 shards, recall exactly 0.90:** hash at least 340 QPS (its cheapest setting is already above the target); cluster <= 1.21x hash (rounds: 1.26, 1.15, 1.19; geometric mean 1.20x; one-sided paired test, uncorrected p = 0.990) - not shown to differ (hash is only a lower bound, so only a hash win could be shown); cluster+rep20% <= 1.46x hash (rounds: 1.48, 1.43, 1.43; geometric mean 1.44x; one-sided paired test, uncorrected p = 1.000) - not shown to differ (hash is only a lower bound, so only a hash win could be shown).
- **4 shards, recall exactly 0.95:** hash 339 QPS; cluster 0.97x hash (rounds: 1.02, 0.98, 0.93; geometric mean 0.98x; paired test, Holm-corrected p = 1.000) - **no clear difference**; cluster+rep20% 1.16x hash (rounds: 1.15, 1.12, 1.16; geometric mean 1.14x; paired test, uncorrected p = 0.005) - faster than hash (exploratory).
- **4 shards, recall exactly 0.97:** hash 328 QPS; cluster 0.95x hash (rounds: 0.94, 1.01, 0.95; geometric mean 0.96x; paired test, Holm-corrected p = 1.000) - **no clear difference**; cluster+rep20% 1.05x hash (rounds: 1.06, 1.10, 1.01; geometric mean 1.06x; paired test, uncorrected p = 0.144) - no clear difference.
- **4 shards, p=1, rep20%:** recall 0.654 -> 0.716 (+0.063) for 1.20x storage; QPS 905 -> 943.
- **8 shards, recall exactly 0.90:** hash at least 154 QPS (its cheapest setting is already above the target); cluster <= 1.64x hash (rounds: 1.70, 1.40, 1.40; geometric mean 1.50x; one-sided paired test, uncorrected p = 0.987) - not shown to differ (hash is only a lower bound, so only a hash win could be shown); cluster+rep20% <= 1.80x hash (rounds: 1.79, 1.80, 1.75; geometric mean 1.78x; one-sided paired test, uncorrected p = 1.000) - not shown to differ (hash is only a lower bound, so only a hash win could be shown).
- **8 shards, recall exactly 0.95:** hash at least 154 QPS (its cheapest setting is already above the target); cluster <= 1.19x hash (rounds: 0.94, 1.21, 1.22; geometric mean 1.12x; one-sided paired test, Holm-corrected p = 1.000) - not shown to differ (hash is only a lower bound, so only a hash win could be shown); cluster+rep20% <= 1.41x hash (rounds: 1.45, 1.36, 1.28; geometric mean 1.36x; one-sided paired test, uncorrected p = 0.993) - not shown to differ (hash is only a lower bound, so only a hash win could be shown).
- **8 shards, recall exactly 0.97:** hash 150 QPS; cluster 1.05x hash (rounds: 0.87, 1.08, 1.18; geometric mean 1.04x; paired test, Holm-corrected p = 1.000) - **no clear difference**; cluster+rep20% 1.26x hash (rounds: 1.26, 1.13, 1.38; geometric mean 1.25x; paired test, uncorrected p = 0.063) - no clear difference.
- **8 shards, p=1, rep20%:** recall 0.590 -> 0.641 (+0.051) for 1.20x storage; QPS 881 -> 801.

## How sure is this? Intervals and sensitivity checks

Each cell is the geometric mean over the rounds of (clustered speed / hash speed) at the same recall, with a 95% interval in brackets. **The interval is the result**: "no clear difference" above means the test found nothing, not that the two strategies are equal. An interval from 0.6 to 1.4 cannot tell a 40% loss from a 40% gain. "<=" / ">=" mark bounds (one side's cheapest setting is already above the target).

- **as reported**: the comparison above (best curve through neighbouring settings).
- **convex hull**: the same, but the best curve is the convex hull of time per query against recall. Mixing two settings is what interpolating time means, and then any two settings may be mixed, not only neighbours.
- **cross-fitted latency**: the settings are chosen on one latency run and their cost is measured on the other, so picking the best of many noisy values cannot flatter a strategy (cluster has more settings to pick from than hash). Cost here is the mean time of a query sent on its own, not QPS at 16 clients, so it answers a slightly different question; the last column shows the recall the chosen settings actually reached.

These are checks made after the results were seen; none of them is a pre-registered test. Where the three columns agree, the conclusion does not depend on the analysis. Where they disagree, it does, and should be reported as such.

| N | target | family | as reported | convex hull | cross-fitted latency | recall reached (hash / family) |
|---|---|---|---|---|---|---|
| 2 | 0.90 | cluster | <= 1.02x [0.67, 1.55] | <= 1.05x [0.73, 1.52] | <= 0.94x [0.62, 1.41] | 0.937 / 0.900 |
| 2 | 0.90 | cluster+rep20% | <= 1.02x [0.63, 1.66] | <= 1.06x [0.64, 1.76] | <= 0.79x [0.68, 0.92] | 0.937 / 0.899 |
| 2 | 0.95 | cluster | 0.91x [0.61, 1.36] | 0.93x [0.64, 1.35] | 0.84x [0.57, 1.24] | 0.950 / 0.950 |
| 2 | 0.95 | cluster+rep20% | 0.83x [0.48, 1.44] | 0.86x [0.48, 1.54] | 0.77x [0.56, 1.04] | 0.950 / 0.949 |
| 2 | 0.97 | cluster | 0.88x [0.59, 1.31] | 0.89x [0.60, 1.32] | 0.80x [0.50, 1.29] | 0.970 / 0.970 |
| 2 | 0.97 | cluster+rep20% | 0.77x [0.39, 1.53] | 0.78x [0.38, 1.58] | 0.76x [0.50, 1.17] | 0.970 / 0.969 |
| 4 | 0.90 | cluster | <= 1.20x [1.07, 1.34] | <= 1.20x [1.08, 1.34] | <= 1.29x [1.07, 1.54] | 0.947 / 0.900 |
| 4 | 0.90 | cluster+rep20% | <= 1.44x [1.38, 1.51] | <= 1.47x [1.36, 1.59] | <= 1.45x [1.23, 1.71] | 0.947 / 0.900 |
| 4 | 0.95 | cluster | 0.98x [0.87, 1.10] | 1.01x [0.96, 1.06] | <= 1.07x [0.86, 1.32] | 0.950 / 0.950 |
| 4 | 0.95 | cluster+rep20% | 1.14x [1.10, 1.19] | 1.16x [1.09, 1.23] | <= 1.20x [1.01, 1.43] | 0.950 / 0.950 |
| 4 | 0.97 | cluster | 0.96x [0.88, 1.06] | 0.98x [0.89, 1.08] | 0.95x [0.81, 1.11] | 0.970 / 0.970 |
| 4 | 0.97 | cluster+rep20% | 1.06x [0.96, 1.17] | 1.06x [0.96, 1.17] | 0.96x [0.54, 1.70] | 0.970 / 0.970 |
| 8 | 0.90 | cluster | <= 1.50x [1.13, 1.98] | <= 1.65x [1.43, 1.90] | <= 1.60x [1.08, 2.37] | 0.963 / 0.899 |
| 8 | 0.90 | cluster+rep20% | <= 1.78x [1.72, 1.84] | <= 1.84x [1.64, 2.07] | <= 1.77x [1.19, 2.64] | 0.963 / 0.900 |
| 8 | 0.95 | cluster | <= 1.12x [0.78, 1.60] | <= 1.22x [1.20, 1.25] | <= 1.23x [0.87, 1.75] | 0.963 / 0.950 |
| 8 | 0.95 | cluster+rep20% | <= 1.36x [1.16, 1.60] | <= 1.41x [1.27, 1.57] | <= 1.41x [0.95, 2.07] | 0.963 / 0.950 |
| 8 | 0.97 | cluster | 1.04x [0.70, 1.53] | 1.08x [0.90, 1.30] | 1.09x [0.82, 1.45] | 0.970 / 0.970 |
| 8 | 0.97 | cluster+rep20% | 1.25x [0.97, 1.61] | 1.25x [0.98, 1.59] | 1.27x [0.92, 1.77] | 0.970 / 0.970 |

## Throughput at exactly the target recall

Each cell: queries per second on that strategy's best recall-vs-speed curve at exactly the target, and the ratio to hash at the same recall.

| N | target | hash | cluster | cluster+rep20% |
|---|---|---|---|---|
| 2 | 0.80 | >= 617 | 865 (<= 1.40x hash) | 832 (<= 1.35x hash) |
| 2 | 0.90 | >= 617 | 641 (<= 1.04x hash) | 639 (<= 1.03x hash) |
| 2 | 0.95 | 617 | 558 (0.90x hash) | 513 (0.83x hash) |
| 2 | 0.99 | 465 | not reached | not reached |
| 4 | 0.80 | >= 340 | 578 (<= 1.70x hash) | 695 (<= 2.05x hash) |
| 4 | 0.90 | >= 340 | 411 (<= 1.21x hash) | 495 (<= 1.46x hash) |
| 4 | 0.95 | 339 | 329 (0.97x hash) | 392 (1.16x hash) |
| 4 | 0.99 | 279 | 297 (1.06x hash) | 291 (1.04x hash) |
| 8 | 0.80 | >= 154 | 375 (<= 2.44x hash) | 429 (<= 2.79x hash) |
| 8 | 0.90 | >= 154 | 252 (<= 1.64x hash) | 276 (<= 1.80x hash) |
| 8 | 0.95 | >= 154 | 183 (<= 1.19x hash) | 216 (<= 1.41x hash) |
| 8 | 0.99 | 138 | 140 (1.02x hash) | 142 (1.03x hash) |

![Recall vs throughput](exp9_fair_rerun/plots/exp9_recall_vs_qps.png)

Points further right find more true neighbours; points higher serve more queries per second. Each line is a strategy's best curve; points are measured settings with 95% error bars (faint when another setting of the same strategy beats them on both axes). Dotted lines mark recall 0.90 and 0.95. Only hash and plain cluster points on the curve are labelled.

## Descriptive: fastest measured setting that reaches each target

The fastest measured setting whose average recall reaches the target, the recall it actually achieved, and its throughput relative to hash's fastest such setting. Not a fair comparison on its own: hash is often well above the target.

| N | target | hash | cluster | cluster+rep20% |
|---|---|---|---|---|
| 2 | >= 0.80 | ef=32: 618 QPS (recall 0.971) | p=2 ef=16: 597 QPS (recall 0.928), 0.97x hash | p=1 ef=64: 872 QPS (recall 0.848), 1.41x hash |
| 2 | >= 0.90 | ef=32: 618 QPS (recall 0.971) | p=2 ef=16: 597 QPS (recall 0.928), 0.97x hash | p=2 ef=16: 555 QPS (recall 0.934), 0.90x hash |
| 2 | >= 0.95 | ef=32: 618 QPS (recall 0.971) | p=2 ef=64: 502 QPS (recall 0.988), 0.81x hash | p=2 ef=64: 436 QPS (recall 0.988), 0.70x hash |
| 2 | >= 0.99 | ef=128: 399 QPS (recall 0.995) | not reached | not reached |
| 4 | >= 0.80 | ef=16: 340 QPS (recall 0.948) | p=2 ef=16: 563 QPS (recall 0.811), 1.66x hash | p=2 ef=16: 601 QPS (recall 0.850), 1.77x hash |
| 4 | >= 0.90 | ef=16: 340 QPS (recall 0.948) | p=4 ef=16: 337 QPS (recall 0.942), 0.99x hash | p=3 ef=16: 437 QPS (recall 0.919), 1.28x hash |
| 4 | >= 0.95 | ef=32: 323 QPS (recall 0.980) | p=4 ef=64: 296 QPS (recall 0.992), 0.91x hash | p=3 ef=64: 379 QPS (recall 0.961), 1.17x hash |
| 4 | >= 0.99 | ef=64: 266 QPS (recall 0.994) | p=4 ef=64: 296 QPS (recall 0.992), 1.11x hash | p=4 ef=64: 283 QPS (recall 0.994), 1.06x hash |
| 8 | >= 0.80 | ef=16: 154 QPS (recall 0.962) | p=3 ef=16: 330 QPS (recall 0.819), 2.15x hash | p=2 ef=64: 426 QPS (recall 0.801), 2.77x hash |
| 8 | >= 0.90 | ef=16: 154 QPS (recall 0.962) | p=4 ef=64: 251 QPS (recall 0.901), 1.63x hash | p=5 ef=16: 234 QPS (recall 0.925), 1.52x hash |
| 8 | >= 0.95 | ef=16: 154 QPS (recall 0.962) | p=6 ef=64: 161 QPS (recall 0.963), 1.05x hash | p=5 ef=64: 214 QPS (recall 0.955), 1.39x hash |
| 8 | >= 0.99 | ef=64: 129 QPS (recall 0.997) | p=8 ef=64: 136 QPS (recall 0.993), 1.06x hash | p=8 ef=64: 131 QPS (recall 0.995), 1.01x hash |

## Every setting with 95% confidence intervals

| N | family | setting | recall@10 [95% CI] | p50 ms [95% CI] | p99 ms [95% CI] | QPS [95% CI] | shards asked | stored copies | runs | rounds | queries |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 2 | hash | ef=16 | 0.936 [0.928, 0.944] | 2.90 [2.29, 3.52] | 9.81 [0.00, 20.23] | 616 [267, 966] | 2.0 | 1.0 | 6 | 3 | 1000 |
| 2 | hash | ef=32 | 0.971 [0.966, 0.976] | 2.92 [2.52, 3.31] | 10.02 [0.00, 24.92] | 618 [422, 814] | 2.0 | 1.0 | 6 | 3 | 1000 |
| 2 | hash | ef=64 | 0.989 [0.985, 0.992] | 3.37 [3.01, 3.74] | 17.43 [0.00, 47.08] | 490 [454, 526] | 2.0 | 1.0 | 6 | 3 | 1000 |
| 2 | hash | ef=128 | 0.995 [0.993, 0.997] | 3.97 [3.16, 4.78] | 13.61 [3.31, 23.92] | 399 [332, 467] | 2.0 | 1.0 | 6 | 3 | 1000 |
| 2 | cluster | p=1 ef=16 | 0.731 [0.716, 0.747] | 2.06 [1.21, 2.91] | 6.28 [2.63, 9.93] | 1079 [720, 1438] | 1.0 | 1.0 | 6 | 3 | 1000 |
| 2 | cluster | p=1 ef=64 | 0.774 [0.760, 0.789] | 2.30 [1.61, 2.99] | 5.87 [3.31, 8.43] | 949 [690, 1208] | 1.0 | 1.0 | 6 | 3 | 1000 |
| 2 | cluster | p=2 ef=16 | 0.928 [0.918, 0.939] | 3.46 [2.35, 4.58] | 9.90 [7.31, 12.49] | 597 [394, 800] | 2.0 | 1.0 | 6 | 3 | 1000 |
| 2 | cluster | p=2 ef=64 | 0.988 [0.985, 0.991] | 3.92 [3.26, 4.57] | 12.13 [3.54, 20.71] | 502 [472, 531] | 2.0 | 1.0 | 6 | 3 | 1000 |
| 2 | cluster+rep20% | p=1 ef=16 | 0.798 [0.783, 0.813] | 2.08 [1.87, 2.30] | 11.68 [7.36, 15.99] | 792 [550, 1034] | 1.0 | 1.2 | 6 | 3 | 1000 |
| 2 | cluster+rep20% | p=1 ef=64 | 0.848 [0.836, 0.859] | 2.56 [1.96, 3.15] | 14.78 [0.00, 40.08] | 872 [789, 956] | 1.0 | 1.2 | 6 | 3 | 1000 |
| 2 | cluster+rep20% | p=2 ef=16 | 0.934 [0.925, 0.943] | 3.54 [2.55, 4.54] | 9.65 [6.88, 12.41] | 555 [524, 586] | 2.0 | 1.2 | 6 | 3 | 1000 |
| 2 | cluster+rep20% | p=2 ef=64 | 0.988 [0.985, 0.991] | 3.95 [3.08, 4.82] | 14.72 [0.00, 33.57] | 436 [160, 712] | 2.0 | 1.2 | 6 | 3 | 1000 |
| 4 | hash | ef=16 | 0.948 [0.941, 0.955] | 5.61 [4.64, 6.59] | 16.60 [7.10, 26.10] | 340 [288, 392] | 4.0 | 1.0 | 6 | 3 | 1000 |
| 4 | hash | ef=32 | 0.980 [0.976, 0.984] | 5.28 [4.75, 5.81] | 12.51 [9.12, 15.89] | 323 [271, 376] | 4.0 | 1.0 | 6 | 3 | 1000 |
| 4 | hash | ef=64 | 0.994 [0.992, 0.995] | 5.65 [5.55, 5.74] | 14.45 [6.06, 22.84] | 266 [118, 414] | 4.0 | 1.0 | 6 | 3 | 1000 |
| 4 | hash | ef=128 | 0.999 [0.998, 0.999] | 6.71 [6.57, 6.85] | 15.40 [11.63, 19.18] | 251 [231, 270] | 4.0 | 1.0 | 6 | 3 | 1000 |
| 4 | cluster | p=1 ef=16 | 0.627 [0.606, 0.648] | 1.95 [1.65, 2.25] | 5.74 [3.19, 8.29] | 1054 [943, 1165] | 1.0 | 1.0 | 6 | 3 | 1000 |
| 4 | cluster | p=1 ef=64 | 0.654 [0.631, 0.676] | 2.23 [1.95, 2.50] | 6.59 [1.87, 11.32] | 905 [806, 1003] | 1.0 | 1.0 | 6 | 3 | 1000 |
| 4 | cluster | p=2 ef=16 | 0.811 [0.799, 0.823] | 3.33 [2.76, 3.90] | 9.61 [5.09, 14.13] | 563 [365, 760] | 2.0 | 1.0 | 6 | 3 | 1000 |
| 4 | cluster | p=2 ef=64 | 0.849 [0.839, 0.859] | 3.57 [3.10, 4.03] | 9.21 [3.54, 14.88] | 480 [458, 502] | 2.0 | 1.0 | 6 | 3 | 1000 |
| 4 | cluster | p=3 ef=16 | 0.896 [0.888, 0.905] | 4.76 [4.36, 5.16] | 15.05 [9.20, 20.91] | 419 [399, 439] | 3.0 | 1.0 | 6 | 3 | 1000 |
| 4 | cluster | p=4 ef=16 | 0.942 [0.935, 0.949] | 6.27 [5.28, 7.27] | 28.80 [0.00, 78.15] | 337 [299, 375] | 4.0 | 1.0 | 6 | 3 | 1000 |
| 4 | cluster | p=3 ef=64 | 0.942 [0.936, 0.948] | 4.91 [4.48, 5.34] | 13.10 [0.12, 26.07] | 337 [254, 419] | 3.0 | 1.0 | 6 | 3 | 1000 |
| 4 | cluster | p=4 ef=64 | 0.992 [0.990, 0.994] | 6.48 [5.78, 7.18] | 13.49 [8.03, 18.96] | 296 [258, 333] | 4.0 | 1.0 | 6 | 3 | 1000 |
| 4 | cluster+rep20% | p=1 ef=16 | 0.687 [0.664, 0.709] | 1.95 [1.72, 2.17] | 11.27 [0.00, 26.46] | 990 [869, 1110] | 1.0 | 1.2 | 6 | 3 | 1000 |
| 4 | cluster+rep20% | p=1 ef=64 | 0.716 [0.695, 0.738] | 2.35 [1.76, 2.94] | 7.04 [0.42, 13.66] | 943 [864, 1022] | 1.0 | 1.2 | 6 | 3 | 1000 |
| 4 | cluster+rep20% | p=2 ef=16 | 0.850 [0.840, 0.861] | 3.28 [2.44, 4.12] | 15.19 [0.00, 51.47] | 601 [481, 721] | 2.0 | 1.2 | 6 | 3 | 1000 |
| 4 | cluster+rep20% | p=2 ef=64 | 0.888 [0.879, 0.897] | 3.60 [3.42, 3.77] | 8.66 [7.74, 9.59] | 541 [511, 572] | 2.0 | 1.2 | 6 | 3 | 1000 |
| 4 | cluster+rep20% | p=3 ef=16 | 0.919 [0.911, 0.927] | 4.55 [4.03, 5.07] | 10.06 [7.53, 12.59] | 437 [366, 507] | 3.0 | 1.2 | 6 | 3 | 1000 |
| 4 | cluster+rep20% | p=4 ef=16 | 0.950 [0.944, 0.956] | 5.88 [5.06, 6.71] | 16.02 [4.60, 27.45] | 344 [289, 398] | 4.0 | 1.2 | 6 | 3 | 1000 |
| 4 | cluster+rep20% | p=3 ef=64 | 0.961 [0.955, 0.966] | 4.95 [4.57, 5.33] | 10.62 [7.05, 14.20] | 379 [347, 411] | 3.0 | 1.2 | 6 | 3 | 1000 |
| 4 | cluster+rep20% | p=4 ef=64 | 0.994 [0.992, 0.995] | 7.10 [5.14, 9.07] | 29.64 [0.00, 103.43] | 283 [232, 334] | 4.0 | 1.2 | 6 | 3 | 1000 |
| 8 | hash | ef=16 | 0.962 [0.956, 0.967] | 11.54 [7.08, 16.00] | 31.70 [14.23, 49.18] | 154 [101, 206] | 8.0 | 1.0 | 6 | 3 | 1000 |
| 8 | hash | ef=32 | 0.987 [0.984, 0.990] | 11.14 [9.50, 12.78] | 24.84 [17.30, 32.39] | 143 [96, 190] | 8.0 | 1.0 | 6 | 3 | 1000 |
| 8 | hash | ef=64 | 0.997 [0.995, 0.998] | 11.99 [9.17, 14.81] | 55.22 [0.00, 130.60] | 129 [106, 152] | 8.0 | 1.0 | 6 | 3 | 1000 |
| 8 | hash | ef=128 | 0.999 [0.999, 1.000] | 13.30 [12.58, 14.02] | 110.48 [0.00, 349.87] | 100 [9, 190] | 8.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=1 ef=16 | 0.576 [0.552, 0.601] | 1.88 [1.64, 2.13] | 5.49 [0.00, 11.59] | 1002 [743, 1260] | 1.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=1 ef=64 | 0.590 [0.566, 0.614] | 2.13 [1.95, 2.30] | 4.42 [3.69, 5.15] | 881 [712, 1050] | 1.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=2 ef=16 | 0.737 [0.716, 0.758] | 3.18 [2.93, 3.42] | 10.15 [0.00, 21.80] | 571 [489, 653] | 2.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=2 ef=64 | 0.757 [0.737, 0.778] | 3.36 [3.06, 3.66] | 9.84 [0.72, 18.97] | 539 [466, 612] | 2.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=3 ef=16 | 0.819 [0.798, 0.840] | 4.42 [3.89, 4.96] | 15.03 [4.85, 25.21] | 330 [176, 484] | 3.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=3 ef=64 | 0.843 [0.823, 0.862] | 5.77 [3.42, 8.12] | 20.37 [0.00, 50.47] | 320 [229, 412] | 3.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=4 ef=16 | 0.874 [0.861, 0.887] | 6.71 [4.47, 8.94] | 18.51 [2.79, 34.22] | 280 [228, 332] | 4.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=4 ef=64 | 0.901 [0.890, 0.912] | 6.78 [4.34, 9.21] | 19.72 [1.35, 38.09] | 251 [209, 293] | 4.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=5 ef=16 | 0.907 [0.897, 0.917] | 8.11 [5.69, 10.54] | 21.82 [5.58, 38.05] | 215 [184, 247] | 5.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=6 ef=16 | 0.931 [0.924, 0.938] | 9.93 [4.70, 15.17] | 32.19 [0.00, 82.54] | 195 [91, 298] | 6.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=5 ef=64 | 0.937 [0.930, 0.944] | 8.58 [5.93, 11.23] | 23.34 [9.51, 37.17] | 212 [164, 260] | 5.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=7 ef=16 | 0.946 [0.940, 0.951] | 11.10 [6.03, 16.17] | 24.93 [14.30, 35.57] | 159 [112, 207] | 7.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=8 ef=16 | 0.958 [0.953, 0.963] | 12.75 [7.61, 17.89] | 31.29 [15.02, 47.57] | 152 [84, 221] | 8.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=6 ef=64 | 0.963 [0.958, 0.968] | 9.90 [7.04, 12.77] | 21.13 [15.10, 27.15] | 161 [54, 268] | 6.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=7 ef=64 | 0.980 [0.977, 0.983] | 11.95 [6.61, 17.30] | 36.56 [0.00, 79.48] | 153 [115, 192] | 7.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=8 ef=64 | 0.993 [0.992, 0.995] | 13.49 [7.68, 19.31] | 33.78 [9.80, 57.76] | 136 [93, 179] | 8.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=1 ef=16 | 0.625 [0.601, 0.648] | 2.06 [1.51, 2.61] | 7.49 [4.73, 10.25] | 866 [550, 1182] | 1.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=1 ef=64 | 0.641 [0.618, 0.664] | 2.33 [1.65, 3.02] | 7.13 [2.58, 11.67] | 801 [494, 1107] | 1.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=2 ef=16 | 0.778 [0.760, 0.796] | 3.50 [2.53, 4.47] | 11.36 [9.80, 12.92] | 501 [314, 688] | 2.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=2 ef=64 | 0.801 [0.782, 0.820] | 3.72 [2.61, 4.83] | 9.69 [4.34, 15.04] | 426 [365, 487] | 2.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=3 ef=16 | 0.852 [0.837, 0.868] | 5.12 [2.52, 7.71] | 19.02 [0.00, 42.59] | 355 [240, 470] | 3.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=3 ef=64 | 0.878 [0.863, 0.894] | 5.58 [2.63, 8.53] | 16.14 [2.76, 29.53] | 325 [225, 424] | 3.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=4 ef=16 | 0.898 [0.888, 0.908] | 6.77 [3.86, 9.68] | 31.91 [0.00, 104.85] | 281 [185, 377] | 4.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=5 ef=16 | 0.925 [0.917, 0.932] | 8.55 [4.60, 12.49] | 37.25 [0.00, 108.10] | 234 [158, 310] | 5.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=4 ef=64 | 0.926 [0.917, 0.935] | 7.01 [4.15, 9.86] | 20.04 [4.71, 35.37] | 228 [101, 356] | 4.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=6 ef=16 | 0.943 [0.937, 0.949] | 8.79 [7.46, 10.12] | 20.79 [9.64, 31.94] | 199 [147, 250] | 6.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=7 ef=16 | 0.954 [0.948, 0.959] | 9.98 [8.78, 11.17] | 21.17 [19.69, 22.65] | 191 [169, 212] | 7.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=5 ef=64 | 0.955 [0.950, 0.960] | 8.76 [4.94, 12.57] | 22.29 [4.78, 39.80] | 214 [178, 250] | 5.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=8 ef=16 | 0.963 [0.958, 0.967] | 11.85 [9.75, 13.95] | 37.79 [2.98, 72.59] | 140 [38, 242] | 8.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=6 ef=64 | 0.974 [0.971, 0.978] | 9.52 [8.89, 10.15] | 22.23 [5.53, 38.93] | 182 [153, 212] | 6.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=7 ef=64 | 0.986 [0.983, 0.989] | 11.10 [9.68, 12.52] | 28.36 [6.31, 50.40] | 153 [146, 159] | 7.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=8 ef=64 | 0.995 [0.994, 0.997] | 14.46 [5.82, 23.11] | 95.71 [0.00, 393.16] | 131 [103, 159] | 8.0 | 1.2 | 6 | 3 | 1000 |
