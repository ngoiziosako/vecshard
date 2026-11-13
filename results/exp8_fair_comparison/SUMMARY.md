# Experiment 8 summary - SUPERSEDED, do not quote

> **Superseded (note added 13 Nov 2026). Do not use the numbers or conclusions below.**
>
> This summary was written on 20 Oct with the first version of the analysis. Two independent
> reviews found that it flattered clustering, and the conclusions below no longer hold:
>
> - "Clearly faster" here only meant that two confidence intervals did not overlap, and those
>   intervals were about twice too narrow. Every hash run also came before every cluster run,
>   so a slowdown of the laptop could not be told apart from a strategy difference.
> - It compared the fastest setting *at or above* the target, i.e. hash at recall 0.99 with
>   cluster at 0.95.
> - With the corrected analysis the same data give, at 4 shards and recall exactly 0.95,
>   cluster **1.04x** hash (not 1.27x); the 1.62x at 8 shards is an upper bound at recall 0.90
>   (<= 1.54x), with no significance test possible.
> - Experiment 9 repeated the comparison in 3 rounds with random order: at recall 0.95-0.97
>   plain clustering was 0.88-1.04x hash, with intervals too wide to call a winner at 2 and 8
>   shards and within about 12% at 4 shards.
>
> Use instead: `results/exp8_fair_comparison/RESULTS.md` (corrected analysis of this data),
> `results/exp9_fair_rerun/RESULTS.md` and `results/exp9_summary.md`.
> The text below is kept only as a record of what was first written.



Run 20 Oct 2026 on the laptop. Full tables: `results/exp8_fair_comparison/RESULTS.md`. Chart: `results/exp8_fair_comparison/plots/exp8_recall_vs_qps.png`.

## What was fixed
1. **Unfair comparison.** Strategies are now compared at the *same* recall (0.90 and 0.95), not at their own default settings.
2. **Hash was never tuned.** Hash now has its own speed–quality curve (HNSW efSearch 16, 32, 64, 128).
3. **Low recall at p = 1.** Added *boundary replication*: the 10% or 20% of vectors closest to a border between two shards are also stored on the second shard.
4. **Weak statistics.** 5 repeats × 1,000 queries and 3 throughput repeats, with 95% confidence intervals. Recall uses a bootstrap over queries; latency and QPS use a t-interval over repeats.

Setup: 100K MS MARCO vectors (all-MiniLM-L6-v2, 384-d), FAISS HNSW per shard plus PostgreSQL/pgvector storage, gRPC, 2/4/8 shards on a 4-thread laptop (so 8 shards is pessimistic), uniform queries, QPS at 16 client threads.

## Results (QPS at 16 clients; ratio vs hash at the same recall)

| Shards | Recall ≥ 0.90 | Recall ≥ 0.95 |
|---|---|---|
| 2 | hash ef=16 857 vs best clustered 664 → 0.77×, no clear winner | hash ef=64 759 vs 664 → **hash clearly faster** |
| 4 | hash ef=16 424 vs cluster p=3 452 → 1.07×, **no clear winner** | hash ef=64 355 vs cluster+10% rep p=3 450 → **1.27×, clustered clearly faster** |
| 8 | hash ef=16 206 vs cluster+10% rep p=4 334 → **1.62×, clustered clearly faster** | no clustered setting (p ≤ 4) reaches it |

"Clearly" means the 95% confidence intervals do not overlap.

**Boundary replication at p = 1:** recall +0.03 to +0.07 for 1.1–1.2× storage. For example, at 4 shards: 0.666 → 0.699 (10%) → 0.728 (20%). It helps, but p = 1 recall stays at or below 0.85, so it's not a full fix. Its real value shows at 4 shards, p = 3: it lifts recall from 0.942 to 0.953 and so crosses the 0.95 target.

**An earlier laptop run re-read the same way:** at 4 shards and recall ≥ 0.90, cluster's lead is at most 1.35×. Compare that with the old "3×" headline at p = 1.

## The honest conclusion (one sentence)
Clustering-based sharding is faster than hash sharding at equal answer quality only when there are enough shards (4 or more) and the recall target is moderate. The advantage is 1.1–1.6×, not 3×; at 2 shards, hash is as fast or faster.

## Limitations to state
- A laptop with 4 CPU threads (8 shards share threads).
- One dataset (MS MARCO), uniform queries in this experiment, and 100K vectors.
- Cluster used efSearch 64 only (no ef sweep for cluster).
- Replication was tested only at 10% and 20%.
