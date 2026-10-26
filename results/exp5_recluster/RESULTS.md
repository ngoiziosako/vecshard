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

![](plots/exp5_recluster_benefit.png)
![](plots/exp5_recluster_cost.png)
