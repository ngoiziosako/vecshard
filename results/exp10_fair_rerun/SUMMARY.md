# Experiment 10: summary

Run 13–14 Nov 2026 on one laptop, on mains power. The analysis was fixed in advance in
`docs/EXP10_ANALYSIS_PLAN.md`; its primary analysis is the convex hull. The full report is in
`FAIR_COMPARISON.md`, the numbers are in `paired_tests.csv` and `sensitivity.csv`, and the order
of the blocks is in `block_order.csv`.

## Setup

- 100,000 MS MARCO vectors (384 dimensions), FAISS HNSW in each shard, gRPC shard processes, no
  PostgreSQL, uniform queries.
- 5 complete rounds. Each round has its own k-means layout and its own random block order.
- Per setting and round: 2 latency runs of 1,000 queries, and 1 throughput measurement at 16
  clients.
- No boundary replication (`-NoReplication`, as the plan's Changes section records).
- Hash: efSearch 10–128. Cluster: efSearch 16–128, asking p = 1..N shards.

## Rounds

Round 1 first ran on 13 Nov. Windows put the laptop to sleep during its cluster N=8 block
(Kernel-Power event 42 at 23:38 and 00:38; it woke at 06:21). As the plan requires, the whole
round was set aside, in `_set_aside_round1_sleep/`, and run again. Rounds 1–4 then ran from
06:30 to 08:46 on 14 Nov with idle sleep blocked, and no block failed. Each round took about 30
minutes.

## Primary result (6 comparisons, Holm-corrected)

Cluster QPS divided by hash QPS at the same recall@10 (above 1 means cluster is faster). Each
cell gives the geometric mean over 5 rounds and its 95% interval. The wording follows the plan's
rule.

| Shards | Recall 0.95 | Recall 0.97 |
|---|---|---|
| 2 | 0.90x [0.74, 1.09], p = 0.28: **inconclusive** | 0.88x [0.72, 1.07], p = 0.28: **inconclusive** |
| 4 | 1.07x [1.04, 1.10], p = 0.012, 5/5 rounds above 1: **clearly faster** in the primary analysis, **but sensitive to the analysis** (see below) | 0.98x [0.95, 1.01], p = 0.28: **within about 10% of hash** |
| 8 | 1.24x [1.11, 1.38], p = 0.027, 5/5 rounds above 1: **clearly faster** | 1.09x [1.01, 1.17], p = 0.14: **inconclusive** (leans towards cluster) |

Hash throughput at recall 0.95: 736 QPS on 2 shards, 371 on 4 and 183 on 8. On the same
machine, total throughput falls as shards are added, for both strategies.

## Checks (not tests)

| Comparison | Neighbouring settings (Exp 9 method) | Convex hull (primary) | Cross-fitted latency |
|---|---|---|---|
| 4 shards, 0.95 | 1.00x [0.93, 1.07] | 1.07x [1.04, 1.10] | 1.00x [0.93, 1.07] |
| 4 shards, 0.97 | 0.95x [0.89, 1.01] | 0.98x [0.95, 1.01] | 0.91x [0.85, 0.98] |
| 8 shards, 0.95 | 1.24x [1.11, 1.38] | 1.24x [1.11, 1.38] | 1.16x [1.07, 1.25] |
| 8 shards, 0.97 | 1.07x [0.99, 1.16] | 1.09x [1.01, 1.17] | 1.04x [0.96, 1.14] |

- **8 shards, 0.95:** all three analyses give an interval above 1. This is the one result that
  does not depend on the method.
- **4 shards, 0.95:** only the hull shows a gain. Under the plan's rule it is reported as
  "clearly faster under the primary analysis, sensitive to the analysis"; it should not be
  stated as a firm win.
- **4 shards, 0.97:** the cross-fitted check puts cluster slightly behind hash (0.91x). The
  comparison is sensitive to the analysis.

## Things to note in the write-up

- **2 shards, round 0:** this round gave 0.68x at recall 0.95; the other four rounds gave
  0.94–0.99x. Cluster N=2 was the first block of the whole run (position 0 of round 0), and a
  throughput dip was visible during it (243 QPS for a setting that otherwise ran at about 600).
  The plan does not allow dropping rounds, so the result stays "inconclusive". Without round 0,
  cluster would be about 5% slower at 2 shards. That figure is exploratory, chosen after seeing
  the data.
- **Pattern:** cluster's advantage over hash grows with the number of shards. This matches the
  fan-out microbenchmark: each gRPC shard call costs about 1 ms and the laptop handles about
  2,000–2,500 calls/s, so asking fewer shards per query pays off most at 8 shards.
- **Exploratory, recall 0.90:** at 4 and 8 shards, hash's cheapest setting (efSearch 10) is
  already above 0.90, so hash's value is only a bound. Cluster comes out at no more than 1.30x
  (4 shards) and 1.65x (8 shards) of hash. No test is possible there.
- **Limits:** one laptop (8 shards share 4 CPU threads), one dataset, 100,000 vectors, uniform
  queries, 5 rounds. "Not significant" is never reported as "equal".
