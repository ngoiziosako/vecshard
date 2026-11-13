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

![](plots/exp4_recall_vs_cost_nodelay.png)
![](plots/exp4_recall_vs_cost_busynet.png)
