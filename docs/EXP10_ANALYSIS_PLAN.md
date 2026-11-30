# Experiment 10: analysis plan, fixed before the run

Written 13 Nov 2026, before any Experiment 10 measurement exists. The commit that adds this file is the evidence of that: `results/exp10_fair_rerun/` does not exist yet. Any later change to this plan must be listed at the bottom with its date and reason.

Experiment 9's analysis was last edited four minutes after its first round finished, which weakened the claim that its comparisons were fixed in advance (review of 23 Oct, section 5.7). This file exists so that Experiment 10 does not have that problem.

## Question

At the same recall@10, does plain clustering-based sharding serve more queries per second than hash sharding, on 2, 4 and 8 shards?

## Design (what `scripts/exp10_fair_rerun.ps1` runs)

- 100,000 MS MARCO vectors, FAISS HNSW per shard, no PostgreSQL, uniform queries, one laptop.
- 5 rounds (changed from 10, see Changes below). Each round has its own k-means layout (seed 42 + round) and runs six blocks (hash and cluster, on 2, 4 and 8 shards) in an independent random order (numpy, seed 1000 + round), saved to `block_order.csv`.
- Hash: efSearch 10, 12, 16, 32, 64, 128. Cluster: efSearch 16, 32, 64, 128, p = 1..N, boundary replication 0% and 20%.
- Per setting and round: 2 latency runs of 1,000 queries and 1 throughput measurement at 16 clients.
- After each load: a 10 s pause and unrecorded queries to every shard. Settings inside a block run in a seeded random order.

## Primary analysis

1. **Cost measure.** Throughput at 16 clients, smoothed so it never rises with efSearch or p (as in Experiment 9).
2. **Curve.** Each strategy's best curve in a round is the **convex hull** of time per query (1/QPS) against recall. Throughput at exactly the target recall is read off that hull (`tradeoff_analysis.py --primary hull`).
3. **Unit.** The round. Each round gives one ratio, cluster QPS / hash QPS, at the target.
4. **Primary comparisons.** Plain cluster (no replication) against hash at recall **0.95** and **0.97**, on 2, 4 and 8 shards: six comparisons.
5. **Test.** Paired t-test on the log ratios over the rounds, Holm-corrected over the six. If one side is only a bound in some round (its cheapest setting is already above the target), the test is one-sided in the direction the bound still allows. If both sides are bounds, no test is made.
6. **What is reported for every comparison,** whatever the test says: the per-round ratios, their geometric mean, and its 95% interval.

## How the result will be worded

| Outcome | Wording |
|---|---|
| Holm-corrected p < 0.05 and every round on the same side of 1 | "clearly faster" or "clearly slower" than hash |
| Not that, and the 95% interval lies inside 0.90 to 1.11 | "within about 10% of hash" |
| Anything else | "inconclusive", with the interval |

"No significant difference" will never be reported as "the strategies are equal".

## Rounds that count

- A round counts only if all six blocks finished, on mains power, without interruption.
- An interrupted round is set aside whole and rerun whole. Its partial rows are not used.
- The plan is 10 rounds (changed to 5 on 13 Nov 2026, before any round was run; see Changes below). If fewer are complete when the analysis has to be done, all complete rounds are used and their number is stated. Rounds are never added or dropped because of what the results look like.

## Checks reported next to the primary analysis (not tests)

- The Experiment 9 method: the curve through neighbouring settings instead of the hull.
- Cross-fitted latency: settings chosen on one latency run of a round, cost measured on the other.
- The summed index time per query (`sum_index_ms`), to show how much of the cost is search work and how much is the fixed cost of a shard call.
- The block order of every round, and whether any block position is associated with speed.

If the primary analysis and a check disagree on a comparison, both are reported and the comparison is called sensitive to the analysis.

## Exploratory (uncorrected p-values, labelled as exploratory)

- Cluster with 20% boundary replication against hash, at every target. Not run in the shortened version (see Changes).
- Recall 0.90.
- Anything else noticed after the data are seen.

## Known limits that this experiment does not remove

- One laptop: 8 shards share 4 CPU threads, and throughput is limited by a fixed cost per shard call (measured separately by `scripts/fanout_microbench.py`).
- One dataset, one embedding model, 100,000 vectors, uniform queries.

## Changes to this plan

- 13 Nov 2026, before any Experiment 10 round exists: rounds reduced from 10 to 5, and the
  run uses `-NoReplication`, so the 20% replication comparison is not measured. Reason: a
  10-round run takes about 15 hours; 5 rounds take about 7 and leave time for the multi-machine
  run. The primary comparisons and the analysis are unchanged. The number of rounds is
  stated with every result. With 5 rounds, "clearly" is only possible for large, consistent
  differences; expect "inconclusive" otherwise, which is reported as such.
