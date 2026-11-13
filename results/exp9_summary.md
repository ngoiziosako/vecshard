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

## Corrections after the review of 23 Oct (added 13 Nov 2026)

Read the summary above with these changes (details: `docs/REVIEW_2026-10-23.md`; numbers:
`results/exp9_fair_rerun/sensitivity.csv`).

1. **"Does not beat hash" is too strong.** Three rounds cannot show that two strategies are
   equal. Report the geometric mean of the per-round ratios with its 95% interval:

   | Shards | Target recall | Cluster/hash, geometric mean [95% interval] | What can be said |
   |---|---|---|---|
   | 2 | 0.95 | 0.91x [0.61, 1.36] | inconclusive |
   | 2 | 0.97 | 0.88x [0.59, 1.31] | inconclusive |
   | 4 | 0.95 | 0.98x [0.87, 1.10] | within about 12% of hash |
   | 4 | 0.97 | 0.96x [0.88, 1.06] | within about 12% of hash |
   | 8 | 0.95 | <= 1.12x (hash only a lower bound) | cannot tell |
   | 8 | 0.97 | 1.04x [0.70, 1.53] | inconclusive |

   The table further up shows ratios of the pooled curves (0.90x, 0.85x, ...); the tested
   quantity is the per-round geometric mean given here.
2. **Run order.** The block order was not properly random: cluster on 2 shards ran last in
   every round, after hash on 2 shards. This is the comparison where hash came out ahead, so
   treat the 2-shard result as possibly biased.
3. **Replication, 4 shards, recall 0.95:** report as 1.14x [1.10, 1.19], exploratory. It is one
   of 12 exploratory tests (Bonferroni p about 0.06), and it costs 1.2x storage.
4. **What limits throughput.** QPS x shards asked stays near 1,000-1,350 for every setting, so
   the ratios mostly measure how many shard calls each strategy needs on this laptop's
   Python/gRPC stack, not search work. Its source is not yet isolated.
5. **Sensitivity.** Reading the curves off their convex hull, or choosing settings on one
   latency run and measuring on the other, changes no conclusion above: no primary comparison
   becomes significant under any of the three analyses.

