# Experiment 11: summary (separate machines on Azure)

Run on 14 Nov 2026 in Azure Denmark East. The analysis was fixed in advance in
`docs/MULTIMACHINE_ANALYSIS_PLAN.md`; its primary analysis is the convex hull, as in
Experiment 10. The full report is in `FAIR_COMPARISON.md`.

## Setup

- **Machines:** one coordinator VM (Standard_DS2_v2, 2 vCPUs) and four shard VMs
  (Standard_F1s, 1 vCPU each), in one virtual network. Each shard runs on its own machine.
  The 2-shard blocks use the first two shard VMs. 8 shards did not fit the student quota.
- **Data and settings:** the same as Experiment 10. 100,000 MS MARCO vectors, FAISS HNSW in
  each shard, gRPC, no PostgreSQL, uniform queries. Hash efSearch 10–128; cluster efSearch
  16–128 with p = 1..N; no replication.
- **Measurements:** per setting and round, 2 latency runs of 1,000 queries and 1 throughput
  measurement at 16 clients. Throughput is spread over 2 coordinator processes (8 threads
  each).
- **Rounds:** 5 complete rounds, each with its own k-means layout and a random block order
  (`block_order.csv`). No block failed and no VM was lost.
- **Versions:** the package versions were the same as on the laptop
  (`pip_freeze_coordinator.txt`).

## Primary result (4 comparisons, Holm-corrected)

Cluster QPS divided by hash QPS at the same recall@10 (above 1 means cluster is faster). Each
cell gives the geometric mean over 5 rounds and its 95% interval. The wording follows the plan's
rule.

| Shards | Recall 0.95 | Recall 0.97 |
|---|---|---|
| 2 | 0.98x [0.96, 1.00], p = 0.17: **within about 10% of hash** | 0.98x [0.95, 1.00], p = 0.17: **within about 10% of hash** |
| 4 | 1.07x [1.02, 1.12], p = 0.083: **inconclusive** (leans towards cluster; the interval just passes 1.11) | 0.99x [0.95, 1.03], p = 0.64: **within about 10% of hash** |

Hash throughput at recall 0.95: 1,953 QPS on 2 shards and 1,409 on 4 shards. That is 2.7x and
3.8x the laptop's figures for the same settings (Experiment 10: 736 and 371).

## Checks (not tests)

| Comparison | Neighbouring settings | Convex hull (primary) | Cross-fitted latency |
|---|---|---|---|
| 2 shards, 0.95 | 0.98x [0.96, 1.00] | 0.98x [0.96, 1.00] | 0.98x [0.87, 1.11] |
| 2 shards, 0.97 | 0.97x [0.95, 1.00] | 0.98x [0.95, 1.00] | 0.96x [0.86, 1.08] |
| 4 shards, 0.95 | 1.03x [0.94, 1.12] | 1.07x [1.02, 1.12] | 1.00x [0.94, 1.07] |
| 4 shards, 0.97 | 0.97x [0.93, 1.02] | 0.99x [0.95, 1.03] | 1.00x [0.94, 1.07] |

- **Coordinator:** CPU use, sampled every 10 s over the whole run, had a median of 38%, a 95th
  percentile of 59% and a maximum of 64%. The coordinator was not saturated, so the results are
  not coordinator-limited.
- **Network:** ping round trip from the coordinator to the shards had a median of 2.1 ms
  (`rtt.csv`).
- **Agreement:** the three analyses agree at 2 shards. At 4 shards and recall 0.95 only the hull
  puts the interval above 1, which is the same pattern as Experiment 10.

## How this reads next to Experiment 10 (one laptop)

- **2 shards:** on separate machines the two strategies are within a few percent of each
  other, and the interval is narrow. On the laptop the 2-shard result was inconclusive, with a
  wide interval and one outlier round.
- **4 shards, recall 0.95:** both experiments show cluster about 7% ahead under the hull. The
  other analyses do not confirm it on either setup.
- **4 shards, recall 0.97:** both experiments put cluster within a few percent of hash.
- **Separate machines raise throughput 3–4x** but do not change the ranking. The equal-recall
  difference between the strategies stays small at 2 and 4 shards.
- **What remains open:** the clear cluster advantage that Experiment 10 found at 8 shards could
  not be tested on separate machines, because 8 shards need 10 vCPUs and the student quota is 6.

## Limits

- One region, one cloud, one dataset, uniform queries, 5 rounds.
- The shard VMs are small (1 vCPU), on shared hosts.
- The run had no Azure auto-shutdown, which is not offered in Denmark East. A timer on the
  laptop was the safety net. All resources were deleted after the results were downloaded.
