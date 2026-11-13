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

![](plots/exp3_recall_vs_shards_asked.png)
![](plots/exp3_latency_and_qps_vs_shards.png)
