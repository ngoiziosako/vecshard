# Fair comparison: exp10_fair_rerun


**How to read this (analysis version 3).** Throughput is first made non-increasing in efSearch and p for each strategy (doing more work cannot be faster; the rest is noise). The comparison table reads each strategy's best recall-vs-speed curve at exactly the target, interpolating the time per query. ">=" means even the cheapest tested setting is above the target, so its value is a lower bound; a ratio then gets "<=" or ">=", and "?" when both sides are lower bounds. The measured-settings table is descriptive only: it often compares hash at a recall well above the target.

**Primary analysis: convex hull.** For this experiment the best curve of each strategy is the convex hull of time per query against recall, not the line through neighbouring settings (this was fixed before the experiment ran: docs/EXP10_ANALYSIS_PLAN.md). Interpolating time means running a share of the queries at one setting and the rest at another, and any two settings may be mixed that way. The comparison table, the round-by-round ratios and the tests below all use it.

**Rounds.** Each round used a fresh k-means layout and measured both strategies in a random order, so the round is the unit of repetition. Recall intervals include the variation between layouts; latency and QPS intervals use the round means. Strategies are compared round by round: each round gives one exact-target ratio. The primary comparisons, fixed in advance, are plain cluster vs hash at recall 0.95 and 0.97; "clearly" needs their Holm-corrected paired t-test (on log ratios) below 0.05 AND every round agreeing. Other lines (replication, recall 0.90) are exploratory, with uncorrected p-values. With only a few rounds (the per-round ratios list them) only large, consistent differences can be shown. Hash does not depend on the k-means seed, so only its timing varies between rounds.

## What the numbers say

- **2 shards, recall exactly 0.90:** hash 780 QPS; cluster 0.98x hash (rounds: 0.75, 1.06, 1.02, 1.03, 1.05; geometric mean 0.97x; paired test, uncorrected p = 0.709) - no clear difference.
- **2 shards, recall exactly 0.95:** hash 736 QPS; cluster 0.91x hash (rounds: 0.68, 0.99, 0.94, 0.95, 0.96; geometric mean 0.90x; paired test, Holm-corrected p = 0.283) - **no clear difference**.
- **2 shards, recall exactly 0.97:** hash 718 QPS; cluster 0.89x hash (rounds: 0.66, 0.97, 0.94, 0.93, 0.93; geometric mean 0.88x; paired test, Holm-corrected p = 0.283) - **no clear difference**.
- **4 shards, recall exactly 0.90:** hash at least 382 QPS (its cheapest setting is already above the target); cluster <= 1.30x hash (rounds: 1.30, 1.32, 1.30, 1.32, 1.26; geometric mean 1.30x; one-sided paired test, uncorrected p = 1.000) - not shown to differ (hash is only a lower bound, so only a hash win could be shown).
- **4 shards, recall exactly 0.95:** hash 371 QPS; cluster 1.07x hash (rounds: 1.06, 1.10, 1.08, 1.05, 1.04; geometric mean 1.07x; paired test, Holm-corrected p = 0.012) - **clearly faster than hash**.
- **4 shards, recall exactly 0.97:** hash 361 QPS; cluster 0.98x hash (rounds: 0.98, 0.99, 1.00, 0.95, 0.98; geometric mean 0.98x; paired test, Holm-corrected p = 0.277) - **no clear difference**.
- **8 shards, recall exactly 0.90:** hash at least 186 QPS (its cheapest setting is already above the target); cluster <= 1.67x hash (rounds: 2.03, 1.62, 1.54, 1.57, 1.55; geometric mean 1.65x; one-sided paired test, uncorrected p = 1.000) - not shown to differ (hash is only a lower bound, so only a hash win could be shown).
- **8 shards, recall exactly 0.95:** hash 183 QPS; cluster 1.24x hash (rounds: 1.44, 1.21, 1.19, 1.18, 1.18; geometric mean 1.24x; paired test, Holm-corrected p = 0.027) - **clearly faster than hash**.
- **8 shards, recall exactly 0.97:** hash 179 QPS; cluster 1.07x hash (rounds: 1.21, 1.04, 1.06, 1.05, 1.07; geometric mean 1.09x; paired test, Holm-corrected p = 0.144) - **no clear difference**.

## How sure is this? Intervals and sensitivity checks

Each cell is the geometric mean over the rounds of (clustered speed / hash speed) at the same recall, with a 95% interval in brackets. **The interval is the result**: "no clear difference" above means the test found nothing, not that the two strategies are equal. An interval from 0.6 to 1.4 cannot tell a 40% loss from a 40% gain. "<=" / ">=" mark bounds (one side's cheapest setting is already above the target).

- **as reported**: the comparison above (best curve through neighbouring settings).
- **convex hull**: the same, but the best curve is the convex hull of time per query against recall. Mixing two settings is what interpolating time means, and then any two settings may be mixed, not only neighbours.
- **cross-fitted latency**: the settings are chosen on one latency run and their cost is measured on the other, so picking the best of many noisy values cannot flatter a strategy (cluster has more settings to pick from than hash). Cost here is the mean time of a query sent on its own, not QPS at 16 clients, so it answers a slightly different question; the last column shows the recall the chosen settings actually reached.

These are checks made after the results were seen; none of them is a pre-registered test. Where the three columns agree, the conclusion does not depend on the analysis. Where they disagree, it does, and should be reported as such.

| N | target | family | neighbouring settings | convex hull (primary) | cross-fitted latency | recall reached (hash / family) |
|---|---|---|---|---|---|---|
| 2 | 0.90 | cluster | 0.89x [0.69, 1.14] | 0.97x [0.81, 1.17] | 0.80x [0.49, 1.32] | 0.900 / 0.901 |
| 2 | 0.95 | cluster | 0.86x [0.67, 1.11] | 0.90x [0.74, 1.09] | 0.77x [0.51, 1.18] | 0.950 / 0.950 |
| 2 | 0.97 | cluster | 0.87x [0.68, 1.10] | 0.88x [0.72, 1.07] | 0.78x [0.55, 1.11] | 0.970 / 0.970 |
| 4 | 0.90 | cluster | <= 1.25x [1.21, 1.29] | <= 1.30x [1.27, 1.33] | <= 1.22x [1.13, 1.32] | 0.915 / 0.900 |
| 4 | 0.95 | cluster | 1.00x [0.93, 1.07] | 1.07x [1.04, 1.10] | 1.00x [0.93, 1.07] | 0.950 / 0.949 |
| 4 | 0.97 | cluster | 0.95x [0.89, 1.01] | 0.98x [0.95, 1.01] | 0.91x [0.85, 0.98] | 0.970 / 0.969 |
| 8 | 0.90 | cluster | <= 1.60x [1.35, 1.90] | <= 1.65x [1.43, 1.91] | <= 1.50x [1.38, 1.62] | 0.933 / 0.899 |
| 8 | 0.95 | cluster | 1.24x [1.11, 1.38] | 1.24x [1.11, 1.38] | 1.16x [1.07, 1.25] | 0.950 / 0.949 |
| 8 | 0.97 | cluster | 1.07x [0.99, 1.16] | 1.09x [1.01, 1.17] | 1.04x [0.96, 1.14] | 0.970 / 0.969 |

## Throughput at exactly the target recall

Each cell: queries per second on that strategy's best recall-vs-speed curve at exactly the target, and the ratio to hash at the same recall.

| N | target | hash | cluster |
|---|---|---|---|
| 2 | 0.80 | >= 786 | 1,066 (<= 1.36x hash) |
| 2 | 0.90 | 780 | 766 (0.98x hash) |
| 2 | 0.95 | 736 | 672 (0.91x hash) |
| 2 | 0.99 | 623 | 572 (0.92x hash) |
| 4 | 0.80 | >= 382 | 686 (<= 1.80x hash) |
| 4 | 0.90 | >= 382 | 497 (<= 1.30x hash) |
| 4 | 0.95 | 371 | 397 (1.07x hash) |
| 4 | 0.99 | 320 | 321 (1.00x hash) |
| 8 | 0.80 | >= 186 | 484 (<= 2.60x hash) |
| 8 | 0.90 | >= 186 | 310 (<= 1.67x hash) |
| 8 | 0.95 | 183 | 227 (1.24x hash) |
| 8 | 0.99 | 167 | 155 (0.93x hash) |

![Recall vs throughput](plots/exp10_recall_vs_qps.png)

Points further right find more true neighbours; points higher serve more queries per second. Each line is a strategy's best curve; points are measured settings with 95% error bars (faint when another setting of the same strategy beats them on both axes). Dotted lines mark recall 0.90 and 0.95. Only hash and plain cluster points on the curve are labelled.

## Descriptive: fastest measured setting that reaches each target

The fastest measured setting whose average recall reaches the target, the recall it actually achieved, and its throughput relative to hash's fastest such setting. Not a fair comparison on its own: hash is often well above the target.

| N | target | hash | cluster |
|---|---|---|---|
| 2 | >= 0.80 | ef=10: 786 QPS (recall 0.893) | p=2 ef=32: 647 QPS (recall 0.968), 0.82x hash |
| 2 | >= 0.90 | ef=12: 768 QPS (recall 0.912) | p=2 ef=32: 647 QPS (recall 0.968), 0.84x hash |
| 2 | >= 0.95 | ef=32: 717 QPS (recall 0.971) | p=2 ef=32: 647 QPS (recall 0.968), 0.90x hash |
| 2 | >= 0.99 | ef=128: 537 QPS (recall 0.994) | p=2 ef=128: 503 QPS (recall 0.996), 0.94x hash |
| 4 | >= 0.80 | ef=12: 386 QPS (recall 0.929) | p=2 ef=16: 671 QPS (recall 0.809), 1.74x hash |
| 4 | >= 0.90 | ef=12: 386 QPS (recall 0.929) | p=3 ef=32: 455 QPS (recall 0.928), 1.18x hash |
| 4 | >= 0.95 | ef=32: 356 QPS (recall 0.980) | p=4 ef=32: 329 QPS (recall 0.977), 0.92x hash |
| 4 | >= 0.99 | ef=64: 309 QPS (recall 0.994) | p=4 ef=64: 319 QPS (recall 0.991), 1.03x hash |
| 8 | >= 0.80 | ef=10: 186 QPS (recall 0.932) | p=3 ef=16: 446 QPS (recall 0.819), 2.39x hash |
| 8 | >= 0.90 | ef=10: 186 QPS (recall 0.932) | p=4 ef=64: 302 QPS (recall 0.900), 1.62x hash |
| 8 | >= 0.95 | ef=16: 186 QPS (recall 0.961) | p=6 ef=32: 223 QPS (recall 0.953), 1.20x hash |
| 8 | >= 0.99 | ef=64: 151 QPS (recall 0.997) | p=8 ef=64: 148 QPS (recall 0.994), 0.98x hash |

## Every setting with 95% confidence intervals

| N | family | setting | recall@10 [95% CI] | p50 ms [95% CI] | p99 ms [95% CI] | QPS [95% CI] | shards asked | stored copies | runs | rounds | queries |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 2 | hash | ef=10 | 0.893 [0.883, 0.904] | 2.71 [2.37, 3.06] | 4.37 [3.31, 5.43] | 786 [634, 938] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 2 | hash | ef=12 | 0.912 [0.902, 0.922] | 2.74 [2.45, 3.04] | 5.40 [3.15, 7.64] | 768 [648, 888] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 2 | hash | ef=16 | 0.936 [0.928, 0.944] | 2.81 [2.47, 3.14] | 5.37 [2.91, 7.83] | 750 [624, 877] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 2 | hash | ef=32 | 0.971 [0.966, 0.976] | 2.89 [2.60, 3.18] | 4.95 [3.37, 6.53] | 717 [595, 839] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 2 | hash | ef=64 | 0.988 [0.985, 0.991] | 3.10 [2.77, 3.42] | 4.68 [3.79, 5.57] | 661 [523, 800] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 2 | hash | ef=128 | 0.994 [0.992, 0.997] | 3.59 [3.11, 4.08] | 12.22 [0.00, 31.06] | 537 [447, 627] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 2 | cluster | p=1 ef=16 | 0.739 [0.723, 0.756] | 2.04 [1.94, 2.13] | 6.19 [0.00, 12.82] | 1243 [1186, 1300] | 1.0 | 1.0 | 10 | 5 | 1000 |
| 2 | cluster | p=1 ef=32 | 0.768 [0.753, 0.783] | 2.09 [2.01, 2.16] | 3.83 [2.88, 4.79] | 1217 [1115, 1319] | 1.0 | 1.0 | 10 | 5 | 1000 |
| 2 | cluster | p=1 ef=64 | 0.782 [0.767, 0.797] | 2.26 [2.15, 2.37] | 3.58 [2.50, 4.66] | 1132 [996, 1269] | 1.0 | 1.0 | 10 | 5 | 1000 |
| 2 | cluster | p=1 ef=128 | 0.788 [0.772, 0.803] | 2.57 [2.45, 2.69] | 3.67 [3.01, 4.33] | 969 [852, 1086] | 1.0 | 1.0 | 10 | 5 | 1000 |
| 2 | cluster | p=2 ef=16 | 0.928 [0.920, 0.936] | 3.46 [3.09, 3.84] | 14.80 [0.00, 37.86] | 582 [346, 819] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 2 | cluster | p=2 ef=32 | 0.968 [0.963, 0.973] | 3.53 [3.28, 3.77] | 8.10 [1.67, 14.52] | 647 [629, 664] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 2 | cluster | p=2 ef=64 | 0.987 [0.985, 0.990] | 3.65 [3.57, 3.74] | 9.22 [2.55, 15.89] | 617 [549, 685] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 2 | cluster | p=2 ef=128 | 0.996 [0.994, 0.997] | 4.09 [3.92, 4.27] | 10.05 [3.65, 16.46] | 503 [447, 560] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 4 | hash | ef=10 | 0.915 [0.907, 0.924] | 4.92 [4.42, 5.42] | 10.48 [5.80, 15.16] | 378 [329, 426] | 4.0 | 1.0 | 10 | 5 | 1000 |
| 4 | hash | ef=12 | 0.929 [0.921, 0.937] | 4.95 [4.24, 5.65] | 12.79 [0.11, 25.47] | 386 [299, 473] | 4.0 | 1.0 | 10 | 5 | 1000 |
| 4 | hash | ef=16 | 0.948 [0.941, 0.955] | 4.95 [4.42, 5.49] | 9.95 [5.84, 14.07] | 367 [306, 429] | 4.0 | 1.0 | 10 | 5 | 1000 |
| 4 | hash | ef=32 | 0.980 [0.976, 0.984] | 5.21 [4.58, 5.85] | 8.64 [6.90, 10.38] | 356 [297, 416] | 4.0 | 1.0 | 10 | 5 | 1000 |
| 4 | hash | ef=64 | 0.994 [0.992, 0.996] | 5.60 [5.01, 6.18] | 8.33 [7.32, 9.33] | 309 [255, 362] | 4.0 | 1.0 | 10 | 5 | 1000 |
| 4 | hash | ef=128 | 0.998 [0.998, 0.999] | 6.47 [5.55, 7.39] | 14.72 [0.00, 31.04] | 270 [229, 310] | 4.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=1 ef=16 | 0.621 [0.602, 0.639] | 1.86 [1.68, 2.04] | 2.89 [2.23, 3.56] | 1243 [1072, 1414] | 1.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=1 ef=32 | 0.639 [0.620, 0.659] | 2.11 [1.97, 2.24] | 4.84 [2.51, 7.17] | 1125 [1070, 1180] | 1.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=1 ef=64 | 0.647 [0.628, 0.665] | 2.17 [1.94, 2.39] | 3.25 [2.53, 3.96] | 1105 [933, 1278] | 1.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=1 ef=128 | 0.649 [0.630, 0.667] | 2.46 [2.23, 2.68] | 4.60 [2.47, 6.72] | 971 [819, 1124] | 1.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=2 ef=16 | 0.809 [0.797, 0.820] | 3.42 [3.02, 3.82] | 7.06 [4.09, 10.03] | 671 [603, 738] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=2 ef=32 | 0.835 [0.824, 0.847] | 3.39 [3.11, 3.67] | 7.18 [5.62, 8.73] | 630 [533, 727] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=2 ef=64 | 0.846 [0.835, 0.856] | 3.49 [3.17, 3.82] | 5.80 [3.69, 7.90] | 594 [507, 681] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=2 ef=128 | 0.850 [0.839, 0.860] | 3.81 [3.52, 4.10] | 6.27 [4.84, 7.70] | 474 [349, 599] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=3 ef=16 | 0.896 [0.888, 0.905] | 4.30 [3.85, 4.75] | 6.42 [5.27, 7.58] | 487 [385, 589] | 3.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=3 ef=32 | 0.928 [0.921, 0.935] | 4.52 [4.12, 4.92] | 6.77 [5.93, 7.62] | 455 [388, 523] | 3.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=3 ef=64 | 0.941 [0.935, 0.946] | 4.98 [4.73, 5.24] | 10.58 [6.42, 14.75] | 412 [344, 479] | 3.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=4 ef=16 | 0.942 [0.936, 0.949] | 5.58 [4.99, 6.17] | 10.31 [5.55, 15.08] | 367 [311, 423] | 4.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=3 ef=128 | 0.945 [0.940, 0.950] | 5.56 [4.87, 6.24] | 10.51 [6.03, 14.99] | 345 [296, 395] | 3.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=4 ef=32 | 0.977 [0.974, 0.981] | 5.85 [5.40, 6.29] | 9.61 [7.75, 11.48] | 329 [257, 400] | 4.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=4 ef=64 | 0.991 [0.990, 0.993] | 6.22 [5.63, 6.80] | 11.01 [7.59, 14.43] | 319 [269, 369] | 4.0 | 1.0 | 10 | 5 | 1000 |
| 4 | cluster | p=4 ef=128 | 0.997 [0.996, 0.998] | 6.95 [6.44, 7.46] | 13.55 [6.13, 20.97] | 273 [229, 317] | 4.0 | 1.0 | 10 | 5 | 1000 |
| 8 | hash | ef=10 | 0.932 [0.924, 0.939] | 9.01 [8.17, 9.85] | 17.28 [11.68, 22.87] | 186 [179, 193] | 8.0 | 1.0 | 10 | 5 | 1000 |
| 8 | hash | ef=12 | 0.945 [0.938, 0.951] | 9.84 [8.75, 10.94] | 21.32 [5.17, 37.47] | 176 [172, 179] | 8.0 | 1.0 | 10 | 5 | 1000 |
| 8 | hash | ef=16 | 0.961 [0.956, 0.967] | 9.18 [8.40, 9.96] | 30.17 [3.24, 57.09] | 186 [159, 213] | 8.0 | 1.0 | 10 | 5 | 1000 |
| 8 | hash | ef=32 | 0.986 [0.984, 0.989] | 9.77 [9.23, 10.32] | 25.74 [1.94, 49.54] | 176 [152, 201] | 8.0 | 1.0 | 10 | 5 | 1000 |
| 8 | hash | ef=64 | 0.997 [0.995, 0.998] | 10.73 [10.59, 10.87] | 21.19 [4.73, 37.65] | 151 [139, 162] | 8.0 | 1.0 | 10 | 5 | 1000 |
| 8 | hash | ef=128 | 0.999 [0.999, 1.000] | 11.58 [10.62, 12.55] | 21.37 [15.90, 26.83] | 138 [123, 153] | 8.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=1 ef=16 | 0.569 [0.548, 0.589] | 1.90 [1.71, 2.10] | 3.82 [1.22, 6.43] | 1134 [1016, 1253] | 1.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=1 ef=32 | 0.579 [0.558, 0.600] | 1.94 [1.79, 2.10] | 3.34 [2.28, 4.40] | 1095 [977, 1213] | 1.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=1 ef=64 | 0.582 [0.562, 0.603] | 2.12 [2.02, 2.21] | 4.00 [2.59, 5.42] | 1057 [901, 1213] | 1.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=1 ef=128 | 0.583 [0.562, 0.604] | 2.32 [2.16, 2.47] | 3.36 [2.92, 3.81] | 945 [812, 1078] | 1.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=2 ef=16 | 0.735 [0.718, 0.751] | 3.22 [3.15, 3.29] | 6.09 [4.17, 8.01] | 605 [549, 662] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=2 ef=32 | 0.749 [0.733, 0.765] | 3.36 [3.33, 3.38] | 5.92 [4.71, 7.13] | 597 [509, 685] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=2 ef=64 | 0.754 [0.739, 0.770] | 3.44 [3.11, 3.77] | 6.01 [2.96, 9.07] | 565 [480, 650] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=2 ef=128 | 0.756 [0.740, 0.771] | 3.69 [3.37, 4.01] | 5.37 [4.56, 6.18] | 512 [432, 593] | 2.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=3 ef=16 | 0.819 [0.805, 0.834] | 4.35 [3.90, 4.80] | 6.80 [5.58, 8.02] | 446 [381, 510] | 3.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=3 ef=32 | 0.836 [0.823, 0.850] | 4.51 [4.05, 4.97] | 7.47 [5.32, 9.62] | 426 [360, 493] | 3.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=3 ef=64 | 0.843 [0.829, 0.857] | 4.82 [4.34, 5.31] | 8.15 [5.99, 10.30] | 392 [325, 460] | 3.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=3 ef=128 | 0.845 [0.832, 0.858] | 5.27 [4.78, 5.76] | 13.71 [1.30, 26.13] | 351 [298, 404] | 3.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=4 ef=16 | 0.873 [0.863, 0.883] | 5.57 [5.02, 6.11] | 9.38 [7.44, 11.32] | 341 [288, 394] | 4.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=4 ef=32 | 0.893 [0.883, 0.902] | 5.80 [5.19, 6.42] | 18.00 [0.00, 40.01] | 326 [269, 382] | 4.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=4 ef=64 | 0.900 [0.892, 0.909] | 6.07 [5.50, 6.64] | 10.33 [7.06, 13.60] | 302 [250, 353] | 4.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=4 ef=128 | 0.903 [0.895, 0.911] | 6.63 [6.02, 7.25] | 9.88 [8.43, 11.32] | 270 [224, 316] | 4.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=5 ef=16 | 0.906 [0.898, 0.914] | 6.77 [6.08, 7.47] | 13.19 [7.96, 18.43] | 279 [231, 327] | 5.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=5 ef=32 | 0.928 [0.921, 0.935] | 7.02 [6.33, 7.70] | 10.68 [9.47, 11.90] | 265 [225, 304] | 5.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=6 ef=16 | 0.930 [0.923, 0.937] | 8.17 [7.10, 9.24] | 14.33 [7.83, 20.83] | 232 [188, 277] | 6.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=5 ef=64 | 0.937 [0.931, 0.943] | 7.59 [7.35, 7.83] | 11.58 [10.01, 13.15] | 245 [203, 286] | 5.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=5 ef=128 | 0.940 [0.934, 0.945] | 8.09 [7.39, 8.78] | 19.57 [0.00, 42.79] | 216 [186, 247] | 5.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=7 ef=16 | 0.946 [0.941, 0.951] | 9.26 [8.30, 10.22] | 14.75 [10.17, 19.33] | 206 [168, 243] | 7.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=6 ef=32 | 0.953 [0.948, 0.958] | 8.28 [7.43, 9.12] | 12.92 [8.63, 17.21] | 223 [184, 262] | 6.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=8 ef=16 | 0.958 [0.953, 0.962] | 10.57 [9.35, 11.79] | 16.50 [12.38, 20.63] | 176 [148, 203] | 8.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=6 ef=64 | 0.963 [0.959, 0.967] | 8.75 [7.89, 9.61] | 14.65 [9.23, 20.07] | 202 [163, 241] | 6.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=6 ef=128 | 0.966 [0.962, 0.970] | 9.58 [8.77, 10.38] | 13.99 [11.43, 16.54] | 181 [150, 211] | 6.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=7 ef=32 | 0.970 [0.967, 0.974] | 9.55 [8.62, 10.48] | 16.44 [9.41, 23.47] | 191 [156, 226] | 7.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=7 ef=64 | 0.981 [0.978, 0.983] | 10.16 [9.20, 11.12] | 17.54 [12.62, 22.46] | 177 [149, 205] | 7.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=8 ef=32 | 0.983 [0.980, 0.985] | 10.90 [9.97, 11.83] | 16.58 [14.13, 19.03] | 171 [141, 200] | 8.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=7 ef=128 | 0.984 [0.982, 0.987] | 11.08 [10.01, 12.16] | 20.10 [11.86, 28.33] | 145 [141, 149] | 7.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=8 ef=64 | 0.994 [0.992, 0.995] | 11.42 [10.27, 12.57] | 24.96 [2.24, 47.68] | 148 [128, 167] | 8.0 | 1.0 | 10 | 5 | 1000 |
| 8 | cluster | p=8 ef=128 | 0.998 [0.997, 0.999] | 12.77 [12.42, 13.13] | 25.64 [13.52, 37.77] | 136 [117, 154] | 8.0 | 1.0 | 10 | 5 | 1000 |
