# Experiment 9 summary

**Design.** Fair comparison at equal recall@10, repeated in 3 rounds. Each round used a new k-means layout (seeds 42/43/44) and ran the six blocks (hash or cluster on 2/4/8 shards) in a random order. Hash efSearch 16/32/64/128. Cluster efSearch 16/64, probes p = 1..N, boundary replication 0% and 20%. 100K MS MARCO (MiniLM-L6, 384-d), FAISS HNSW + PostgreSQL per shard, one laptop, throughput at 16 clients. Throughput was read at the exact target recall from each strategy's monotone frontier (1/QPS interpolation). Paired t-test on per-round log ratios. Primary comparisons (cluster vs hash at 0.95 and 0.97) were fixed in advance and Holm-corrected.

**Main result.** At recall 0.95-0.97, plain clustering runs at 0.85-1.05x hash throughput on 2-8 shards, with no clear difference (all Holm p = 1.000):

| Shards | Target recall | Hash QPS | Cluster/hash |
|---|---|---|---|
| 2 | 0.95 | 617 | 0.90x |
| 2 | 0.97 | 617 | 0.85x |
| 4 | 0.95 | 339 | 0.97x |
| 4 | 0.97 | 328 | 0.95x |
| 8 | 0.95 | ≥154 | ≤1.19x |
| 8 | 0.97 | 150 | 1.05x |

**Exploratory (uncorrected).**
- With 20% boundary replication: 1.16x at 4 shards / 0.95 (p = 0.005, all rounds agree) and 1.26x at 8 shards / 0.97 (p = 0.063).
- At recall 0.90, cluster reaches up to 1.21x (4 shards) and 1.64x (8 shards). These are upper bounds, because hash's cheapest setting already exceeds 0.90.
- Replication at p = 1 adds 0.05-0.07 recall for 1.2x storage.

**Take-away.** The "3x faster" default-settings headline is mostly a quality difference. At equal quality on one machine, clustering-based sharding does not beat hash sharding; small gains need boundary replication and 4+ shards. The open question is whether the result holds on a dedicated multi-machine testbed, where each extra shard costs a round trip.

**Limits.** 3 rounds (only large, consistent effects detectable), one laptop (8 shards share 4 CPU threads), 100K vectors, uniform queries.
