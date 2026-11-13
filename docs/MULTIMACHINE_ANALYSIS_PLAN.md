# Multi-machine experiment: analysis plan (DRAFT, not yet fixed)

Started 13 Nov 2026. This plan becomes binding only when the file is committed WITHOUT
any "TBD" left in it and before the first VM measurement. Any later change is listed at
the bottom with its date and reason.

## Question

On separate machines, where every shard has its own CPU and the network is a real network,
at the same recall@10, is plain clustering-based sharding faster than hash sharding, on
2, 4 and 8 shards?

This is the question the laptop could not answer. On the laptop, shard calls share 4 CPU
threads and one shard process caps near 2,000 calls per second (results/fanout_*).

## Design

Same comparison as Experiment 10, so the two can be read together:

- Strategies: hash, and plain cluster (no replication). Replication is out of scope here.
- Shard counts: 2, 4, 8, each shard on its own VM (1 vCPU each).
- Data: the same 100,000 MS MARCO vectors, uniform queries.
- Rounds: each round has its own k-means layout (seed 42 + round) and runs the blocks
  (hash and cluster, each shard count) in a random order, saved with the results.
- Settings: hash efSearch 10, 12, 16, 32, 64, 128. Cluster efSearch 16, 32, 64, 128 with
  p = 1..N. The same efSearch grids as Experiment 10.
- Measurement per setting and round: 2 latency runs of 1,000 queries, 1 throughput
  measurement at 16 clients.
- Coordinators: TBD (number of coordinator processes, see the open decisions).

## Open decisions (must be filled in before the plan is fixed)

1. **Number of rounds.** 5 (decided 13 Nov 2026, same as the shortened Experiment 10).
2. **Coordinator processes.** 2 coordinator processes on a 2 vCPU VM, decided 13 Nov 2026. The microbenchmark found one shard process near 2,000
   calls per second, and the laptop coordinator cannot be the limit in this run. The number
   of coordinator processes must be enough that the coordinator is not the bottleneck at
   8 shards; the check is in "Checks" below.
3. **VM sizes and regions.** 1 vCPU per shard and a 2 vCPU coordinator. Quota checked 13 Nov 2026:
   6 vCPUs per region in spaincentral, norwayeast and westus, none in use. So **2 and 4 shards fit**
   (4 and 6 vCPUs); **8 shards does not** (10 vCPUs) unless the quota is raised. The 8-shard case is
   therefore NOT part of this experiment. Region: TBD (pick one where the cluster fits; deploy script tries in order).
4. **Budget and maximum hours.** Azure budget alert set by you in the portal before the first VM is created (amount: TBD by you). Every VM shuts itself down after 6 hours.

## Primary analysis (fixed in advance, as for Experiment 10)

1. Cost measure: throughput at 16 clients, smoothed so it never rises with efSearch or p.
2. Curve: the convex hull of time per query against recall (`tradeoff_analysis.py --primary hull`).
3. Unit: the round. Each round gives one ratio cluster QPS / hash QPS at each target.
4. Primary comparisons: plain cluster against hash at recall 0.95 and 0.97, on 2, 4 and 8
   shards: six comparisons.
5. Test: paired t-test on the log ratios over the rounds, Holm-corrected over the six.
   One-sided if one side is only a bound in some round; no test if both are.
6. Reported for every comparison: the per-round ratios, their geometric mean and its 95%
   interval.

## Wording rule (same as Experiment 10)

| Outcome | Wording |
|---|---|
| Holm-corrected p < 0.05 and every round on the same side of 1 | "clearly faster" or "clearly slower" than hash |
| Not that, and the 95% interval lies inside 0.90 to 1.11 | "within about 10% of hash" |
| Anything else | "inconclusive", with the interval |

"No significant difference" is never reported as "equal".

## Which rounds count

- A round counts only if all blocks finished and every VM stayed up for the whole round.
- A round that loses a VM is set aside whole and rerun whole. Its partial rows are not used.
- If fewer rounds are complete than planned, all complete rounds are used and the number is stated.
  Rounds are never added or dropped because of what the results look like.

## Checks (reported next to the primary analysis, not tests)

- Coordinator check: the calls per second on the coordinator(s) must stay below their own
  limit at 8 shards. If the coordinator is saturated, the run is reported as coordinator-limited
  and the comparison is flagged.
- Network check: the round trip time between VMs (measured before each round).
- Experiment 10 method (curve through neighbouring settings) and cross-fitted latency, as in Experiment 10.
- `sum_index_ms`, to separate search work from the fixed cost of a call.
- Block order of every round, and whether a block's position is associated with its speed.

## Limits this experiment does not remove

- One region, one cloud provider, one dataset, one embedding model, uniform queries only.
- VM noise from shared hosts is not controlled; the round-trip and CPU checks are the only evidence about it.
- The laptop is not a shard in this run.

## Privacy and cleanup

- Cloud resources are tagged `project=vecshard`. Delete them after the last round.
- The project's cloud folder (`cloud/azure/`) contained generated files with IP addresses
  and a deployment key path; keep generated files out of git.

## Changes to this plan

- 13 Nov 2026: decisions 1-4 filled in from the recommendation; 8 shards removed (quota); region still TBD.
