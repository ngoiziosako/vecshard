# Fair comparison: exp11_azure


**How to read this (analysis version 3).** Throughput is first made non-increasing in efSearch and p for each strategy (doing more work cannot be faster; the rest is noise). The comparison table reads each strategy's best recall-vs-speed curve at exactly the target, interpolating the time per query. ">=" means even the cheapest tested setting is above the target, so its value is a lower bound; a ratio then gets "<=" or ">=", and "?" when both sides are lower bounds. The measured-settings table is descriptive only: it often compares hash at a recall well above the target.

**Primary analysis: convex hull.** For this experiment the best curve of each strategy is the convex hull of time per query against recall, not the line through neighbouring settings (this was fixed before the experiment ran: docs/EXP10_ANALYSIS_PLAN.md). Interpolating time means running a share of the queries at one setting and the rest at another, and any two settings may be mixed that way. The comparison table, the round-by-round ratios and the tests below all use it.

**Rounds.** Each round used a fresh k-means layout and measured both strategies in a random order, so the round is the unit of repetition. Recall intervals include the variation between layouts; latency and QPS intervals use the round means. Strategies are compared round by round: each round gives one exact-target ratio. The primary comparisons, fixed in advance, are plain cluster vs hash at recall 0.95 and 0.97; "clearly" needs their Holm-corrected paired t-test (on log ratios) below 0.05 AND every round agreeing. Other lines (replication, recall 0.90) are exploratory, with uncorrected p-values. With only a few rounds (the per-round ratios list them) only large, consistent differences can be shown. Hash does not depend on the k-means seed, so only its timing varies between rounds.

## What the numbers say

- **2 shards, recall exactly 0.90:** hash 2,223 QPS; cluster 0.99x hash (rounds: 0.99, 0.99, 0.97, 1.00, 0.99; geometric mean 0.99x; paired test, uncorrected p = 0.051) - no clear difference.
- **2 shards, recall exactly 0.95:** hash 1,953 QPS; cluster 0.98x hash (rounds: 0.98, 0.98, 1.01, 0.98, 0.97; geometric mean 0.98x; paired test, Holm-corrected p = 0.173) - **no clear difference**.
- **2 shards, recall exactly 0.97:** hash 1,791 QPS; cluster 0.98x hash (rounds: 0.99, 0.99, 0.99, 0.95, 0.97; geometric mean 0.98x; paired test, Holm-corrected p = 0.173) - **no clear difference**.
- **4 shards, recall exactly 0.90:** hash at least 1,409 QPS (its cheapest setting is already above the target); cluster <= 1.23x hash (rounds: 1.26, 1.21, 1.26, 1.16, 1.19; geometric mean 1.22x; one-sided paired test, uncorrected p = 1.000) - not shown to differ (hash is only a lower bound, so only a hash win could be shown).
- **4 shards, recall exactly 0.95:** hash 1,409 QPS; cluster 1.08x hash (rounds: 1.11, 1.04, 1.12, 1.03, 1.05; geometric mean 1.07x; paired test, Holm-corrected p = 0.083) - **no clear difference**.
- **4 shards, recall exactly 0.97:** hash 1,409 QPS; cluster 0.99x hash (rounds: 1.01, 0.95, 1.03, 0.98, 0.99; geometric mean 0.99x; paired test, Holm-corrected p = 0.644) - **no clear difference**.

## How sure is this? Intervals and sensitivity checks

Each cell is the geometric mean over the rounds of (clustered speed / hash speed) at the same recall, with a 95% interval in brackets. **The interval is the result**: "no clear difference" above means the test found nothing, not that the two strategies are equal. An interval from 0.6 to 1.4 cannot tell a 40% loss from a 40% gain. "<=" / ">=" mark bounds (one side's cheapest setting is already above the target).

- **as reported**: the comparison above (best curve through neighbouring settings).
- **convex hull**: the same, but the best curve is the convex hull of time per query against recall. Mixing two settings is what interpolating time means, and then any two settings may be mixed, not only neighbours.
- **cross-fitted latency**: the settings are chosen on one latency run and their cost is measured on the other, so picking the best of many noisy values cannot flatter a strategy (cluster has more settings to pick from than hash). Cost here is the mean time of a query sent on its own, not QPS at 16 clients, so it answers a slightly different question; the last column shows the recall the chosen settings actually reached.

These are checks made after the results were seen; none of them is a pre-registered test. Where the three columns agree, the conclusion does not depend on the analysis. Where they disagree, it does, and should be reported as such.

| N | target | family | neighbouring settings | convex hull (primary) | cross-fitted latency | recall reached (hash / family) |
|---|---|---|---|---|---|---|
| 2 | 0.90 | cluster | 0.94x [0.91, 0.97] | 0.99x [0.98, 1.00] | 1.01x [0.90, 1.13] | 0.900 / 0.900 |
| 2 | 0.95 | cluster | 0.98x [0.96, 1.00] | 0.98x [0.96, 1.00] | 0.98x [0.87, 1.11] | 0.950 / 0.950 |
| 2 | 0.97 | cluster | 0.97x [0.95, 1.00] | 0.98x [0.95, 1.00] | 0.96x [0.86, 1.08] | 0.970 / 0.970 |
| 4 | 0.90 | cluster | <= 1.12x [1.07, 1.18] | <= 1.22x [1.16, 1.27] | <= 1.08x [0.99, 1.18] | 0.915 / 0.899 |
| 4 | 0.95 | cluster | 1.03x [0.94, 1.12] | 1.07x [1.02, 1.12] | 1.00x [0.94, 1.07] | 0.950 / 0.950 |
| 4 | 0.97 | cluster | 0.97x [0.93, 1.02] | 0.99x [0.95, 1.03] | 1.00x [0.94, 1.07] | 0.970 / 0.970 |

## Throughput at exactly the target recall

Each cell: queries per second on that strategy's best recall-vs-speed curve at exactly the target, and the ratio to hash at the same recall.

| N | target | hash | cluster |
|---|---|---|---|
| 2 | 0.80 | >= 2,244 | 2,882 (<= 1.28x hash) |
| 2 | 0.90 | 2,223 | 2,196 (0.99x hash) |
| 2 | 0.95 | 1,953 | 1,915 (0.98x hash) |
| 2 | 0.99 | 1,333 | 1,274 (0.96x hash) |
| 4 | 0.80 | >= 1,409 | 2,210 (<= 1.57x hash) |
| 4 | 0.90 | >= 1,409 | 1,739 (<= 1.23x hash) |
| 4 | 0.95 | 1,409 | 1,522 (1.08x hash) |
| 4 | 0.99 | 1,336 | 1,291 (0.97x hash) |

![Recall vs throughput](plots/exp11_recall_vs_qps.png)

Points further right find more true neighbours; points higher serve more queries per second. Each line is a strategy's best curve; points are measured settings with 95% error bars (faint when another setting of the same strategy beats them on both axes). Dotted lines mark recall 0.90 and 0.95. Only hash and plain cluster points on the curve are labelled.

## Descriptive: fastest measured setting that reaches each target

The fastest measured setting whose average recall reaches the target, the recall it actually achieved, and its throughput relative to hash's fastest such setting. Not a fair comparison on its own: hash is often well above the target.

| N | target | hash | cluster |
|---|---|---|---|
| 2 | >= 0.80 | ef=10: 2,244 QPS (recall 0.893) | p=2 ef=16: 2,059 QPS (recall 0.928), 0.92x hash |
| 2 | >= 0.90 | ef=12: 2,186 QPS (recall 0.912) | p=2 ef=16: 2,059 QPS (recall 0.928), 0.94x hash |
| 2 | >= 0.95 | ef=32: 1,783 QPS (recall 0.971) | p=2 ef=32: 1,814 QPS (recall 0.968), 1.02x hash |
| 2 | >= 0.99 | ef=128: 1,074 QPS (recall 0.994) | p=2 ef=128: 1,098 QPS (recall 0.996), 1.02x hash |
| 4 | >= 0.80 | ef=32: 1,436 QPS (recall 0.980) | p=2 ef=16: 2,055 QPS (recall 0.809), 1.43x hash |
| 4 | >= 0.90 | ef=32: 1,436 QPS (recall 0.980) | p=3 ef=32: 1,606 QPS (recall 0.928), 1.12x hash |
| 4 | >= 0.95 | ef=32: 1,436 QPS (recall 0.980) | p=4 ef=32: 1,350 QPS (recall 0.977), 0.94x hash |
| 4 | >= 0.99 | ef=64: 1,312 QPS (recall 0.994) | p=4 ef=64: 1,283 QPS (recall 0.992), 0.98x hash |

## Every setting with 95% confidence intervals

| N | family | setting | recall@10 [95% CI] | p50 ms [95% CI] | p99 ms [95% CI] | QPS [95% CI] | shards asked | stored copies | runs | rounds | queries |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 2 | hash | ef=10 | 0.893 [0.883, 0.904] | 1.61 [1.55, 1.68] | 2.35 [2.16, 2.54] | 2244 [2223, 2265] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 2 | hash | ef=12 | 0.912 [0.902, 0.922] | 1.63 [1.57, 1.69] | 2.38 [2.20, 2.57] | 2186 [2148, 2224] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 2 | hash | ef=16 | 0.936 [0.928, 0.944] | 1.64 [1.58, 1.71] | 2.47 [2.37, 2.57] | 2086 [2057, 2115] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 2 | hash | ef=32 | 0.971 [0.966, 0.976] | 1.71 [1.65, 1.77] | 2.49 [2.27, 2.72] | 1783 [1748, 1818] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 2 | hash | ef=64 | 0.988 [0.985, 0.991] | 1.82 [1.76, 1.89] | 2.73 [2.65, 2.82] | 1461 [1435, 1488] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 2 | hash | ef=128 | 0.994 [0.992, 0.997] | 2.02 [1.96, 2.09] | 2.98 [2.83, 3.13] | 1074 [1065, 1084] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 2 | cluster | p=1 ef=16 | 0.739 [0.723, 0.756] | 1.41 [1.17, 1.65] | 2.12 [1.90, 2.33] | 3539 [3465, 3614] | 1.0 | 1.0 | 10 | 5 | 1000 |
| 2 | cluster | p=1 ef=32 | 0.768 [0.753, 0.783] | 1.47 [1.29, 1.66] | 2.19 [2.01, 2.37] | 3198 [3095, 3301] | 1.0 | 1.0 | 10 | 5 | 1000 |
| 2 | cluster | p=1 ef=64 | 0.782 [0.767, 0.797] | 1.57 [1.39, 1.74] | 2.31 [2.16, 2.47] | 2663 [2539, 2787] | 1.0 | 1.0 | 10 | 5 | 1000 |
| 2 | cluster | p=1 ef=128 | 0.788 [0.772, 0.803] | 1.79 [1.64, 1.95] | 2.62 [2.43, 2.81] | 2055 [1997, 2114] | 1.0 | 1.0 | 10 | 5 | 1000 |
| 2 | cluster | p=2 ef=16 | 0.928 [0.920, 0.936] | 1.69 [1.53, 1.85] | 2.35 [2.14, 2.55] | 2059 [2031, 2086] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 2 | cluster | p=2 ef=32 | 0.968 [0.963, 0.973] | 1.76 [1.61, 1.92] | 2.62 [2.41, 2.82] | 1814 [1767, 1860] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 2 | cluster | p=2 ef=64 | 0.987 [0.985, 0.990] | 1.88 [1.73, 2.03] | 2.81 [2.53, 3.09] | 1387 [1179, 1595] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 2 | cluster | p=2 ef=128 | 0.996 [0.994, 0.997] | 2.10 [1.96, 2.24] | 3.02 [2.76, 3.28] | 1098 [1082, 1114] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 4 | hash | ef=10 | 0.915 [0.907, 0.924] | 1.98 [1.90, 2.07] | 3.06 [2.81, 3.32] | 1399 [1348, 1450] | 4.0 | 1.0 | 10 | 5 | 1000 |
| 4 | hash | ef=12 | 0.929 [0.921, 0.937] | 1.99 [1.90, 2.08] | 3.23 [2.80, 3.65] | 1406 [1368, 1445] | 4.0 | 1.0 | 10 | 5 | 1000 |
| 4 | hash | ef=16 | 0.948 [0.941, 0.955] | 2.01 [1.95, 2.07] | 3.20 [2.68, 3.71] | 1396 [1254, 1539] | 4.0 | 1.0 | 10 | 5 | 1000 |
| 4 | hash | ef=32 | 0.980 [0.976, 0.984] | 2.07 [1.99, 2.16] | 3.05 [2.97, 3.14] | 1436 [1334, 1538] | 4.0 | 1.0 | 10 | 5 | 1000 |
| 4 | hash | ef=64 | 0.994 [0.992, 0.996] | 2.18 [2.11, 2.25] | 3.43 [3.08, 3.79] | 1312 [1152, 1472] | 4.0 | 1.0 | 10 | 5 | 1000 |
| 4 | hash | ef=128 | 0.998 [0.998, 0.999] | 2.36 [2.29, 2.44] | 3.57 [3.34, 3.79] | 1165 [1143, 1186] | 4.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=1 ef=16 | 0.621 [0.602, 0.639] | 1.35 [1.23, 1.46] | 2.27 [2.14, 2.39] | 3363 [3283, 3444] | 1.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=1 ef=32 | 0.639 [0.620, 0.659] | 1.40 [1.28, 1.53] | 2.34 [2.28, 2.40] | 3401 [3252, 3550] | 1.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=1 ef=64 | 0.647 [0.628, 0.666] | 1.51 [1.39, 1.63] | 2.44 [2.25, 2.63] | 3341 [3298, 3384] | 1.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=1 ef=128 | 0.649 [0.630, 0.667] | 1.70 [1.62, 1.78] | 2.61 [2.48, 2.75] | 3159 [2601, 3717] | 1.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=2 ef=16 | 0.809 [0.797, 0.820] | 1.67 [1.57, 1.78] | 2.57 [2.37, 2.77] | 2055 [1985, 2126] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=2 ef=32 | 0.836 [0.824, 0.847] | 1.73 [1.62, 1.84] | 2.69 [2.28, 3.10] | 2049 [1991, 2108] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=2 ef=64 | 0.846 [0.835, 0.856] | 1.84 [1.73, 1.95] | 2.85 [2.72, 2.98] | 1982 [1958, 2006] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=2 ef=128 | 0.850 [0.839, 0.860] | 2.00 [1.89, 2.11] | 3.15 [2.95, 3.34] | 1960 [1922, 1998] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=3 ef=16 | 0.896 [0.888, 0.905] | 1.87 [1.76, 1.99] | 3.04 [2.56, 3.52] | 1570 [1491, 1649] | 3.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=3 ef=32 | 0.928 [0.922, 0.935] | 1.94 [1.84, 2.05] | 3.18 [2.54, 3.81] | 1606 [1557, 1655] | 3.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=3 ef=64 | 0.941 [0.935, 0.946] | 2.04 [1.92, 2.15] | 3.11 [2.93, 3.29] | 1587 [1552, 1622] | 3.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=4 ef=16 | 0.942 [0.936, 0.949] | 2.08 [1.97, 2.18] | 3.05 [2.86, 3.24] | 1321 [1265, 1376] | 4.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=3 ef=128 | 0.945 [0.940, 0.950] | 2.22 [2.10, 2.33] | 3.43 [2.85, 4.02] | 1504 [1480, 1528] | 3.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=4 ef=32 | 0.977 [0.974, 0.981] | 2.12 [2.02, 2.21] | 3.13 [2.99, 3.28] | 1350 [1294, 1407] | 4.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=4 ef=64 | 0.992 [0.990, 0.994] | 2.25 [2.13, 2.37] | 3.52 [3.08, 3.96] | 1283 [1255, 1311] | 4.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=4 ef=128 | 0.997 [0.996, 0.998] | 2.41 [2.29, 2.53] | 3.60 [3.23, 3.97] | 1200 [1179, 1222] | 4.0 | 1.0 | 10 | 5 | 1000 |
