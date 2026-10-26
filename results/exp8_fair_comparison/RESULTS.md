# Experiment 8: fair comparison at equal recall

**Question.** Earlier results compared strategies at *different* quality: hash found 99% of the true neighbours, cluster p=1 about 67%. Which strategy is really faster when both must reach the same recall? And can storing border vectors twice (boundary replication) fix cluster's low recall at p=1?

**Three fixes in this experiment.**
1. Hash gets its own speed-vs-quality curve: HNSW efSearch 16, 32, 64, 128 (before: 64 only).
2. Boundary replication: the 10% or 20% of vectors closest to a border between two shards are also stored on the second shard. Queries are routed exactly as before.
3. 5 repeats of 1,000 queries and 3 repeats of every throughput point, reported with 95% confidence intervals.

**Setup.** 100K MS MARCO vectors, FAISS HNSW per shard + PostgreSQL storage, 2/4/8 shards on the laptop (8 shards share 4 CPU threads, so treat 8 as pessimistic), uniform queries, throughput at 1/4/16 client threads (the table uses 16). Cluster: p = 1..4 at efSearch 64.

**Analysis version 3 (22 Oct).** The numbers below were recomputed with the corrected method (see the note below and PROJECT_LOG section 17). The measurements themselves are unchanged. Known limits of this experiment, fixed in Experiment 9: all hash runs happened before all cluster runs, one k-means layout only, cluster only at efSearch 64 and p <= 4. Because of the first one, no significance test between the strategies is made here; treat these results as preliminary and use Experiment 9.

**How to read this (analysis version 3).** Throughput is first made non-increasing in efSearch and p for each strategy (doing more work cannot be faster; the rest is noise). The comparison table reads each strategy's best recall-vs-speed curve at exactly the target, interpolating the time per query. ">=" means even the cheapest tested setting is above the target, so its value is a lower bound; a ratio then gets "<=" or ">=", and "?" when both sides are lower bounds. The measured-settings table is descriptive only: it often compares hash at a recall well above the target.

## What the numbers say

- **2 shards, recall exactly 0.90:** hash at least 857 QPS (its cheapest setting is already above the target); cluster <= 0.93x hash; cluster+rep10% <= 1.00x hash; cluster+rep20% <= 1.09x hash. No significance test: every hash run happened before every cluster run, so timing drift cannot be told apart from a strategy difference (see Experiment 9).
- **2 shards, recall exactly 0.95:** hash 809 QPS; cluster 0.86x hash; cluster+rep10% 0.90x hash; cluster+rep20% 0.94x hash. No significance test: every hash run happened before every cluster run, so timing drift cannot be told apart from a strategy difference (see Experiment 9).
- **2 shards, recall exactly 0.97:** hash 756 QPS; cluster 0.88x hash; cluster+rep10% 0.91x hash; cluster+rep20% 0.93x hash. No significance test: every hash run happened before every cluster run, so timing drift cannot be told apart from a strategy difference (see Experiment 9).
- **2 shards, p=1, rep10%:** recall 0.783 -> 0.822 (+0.039) for 1.10x storage; QPS 1,186 -> 1,206.
- **2 shards, p=1, rep20%:** recall 0.783 -> 0.853 (+0.070) for 1.20x storage; QPS 1,186 -> 1,183.
- **4 shards, recall exactly 0.90:** hash at least 424 QPS (its cheapest setting is already above the target); cluster <= 1.17x hash; cluster+rep10% <= 1.31x hash; cluster+rep20% <= 1.44x hash. No significance test: every hash run happened before every cluster run, so timing drift cannot be told apart from a strategy difference (see Experiment 9).
- **4 shards, recall exactly 0.95:** hash 416 QPS; cluster 1.04x hash; cluster+rep10% 1.09x hash; cluster+rep20% 1.13x hash. No significance test: every hash run happened before every cluster run, so timing drift cannot be told apart from a strategy difference (see Experiment 9).
- **4 shards, recall exactly 0.97:** hash 368 QPS; cluster 1.06x hash; cluster+rep10% 1.08x hash; cluster+rep20% 1.10x hash. No significance test: every hash run happened before every cluster run, so timing drift cannot be told apart from a strategy difference (see Experiment 9).
- **4 shards, p=1, rep10%:** recall 0.669 -> 0.702 (+0.032) for 1.10x storage; QPS 1,189 -> 1,158.
- **4 shards, p=1, rep20%:** recall 0.669 -> 0.730 (+0.061) for 1.20x storage; QPS 1,189 -> 1,146.
- **8 shards, recall exactly 0.90:** hash at least 206 QPS (its cheapest setting is already above the target); cluster <= 1.54x hash; cluster+rep10% <= 1.74x hash; cluster+rep20% <= 1.91x hash. No significance test: every hash run happened before every cluster run, so timing drift cannot be told apart from a strategy difference (see Experiment 9).
- **8 shards, recall exactly 0.95:** hash at least 206 QPS (its cheapest setting is already above the target); cluster does not reach it (p up to 4); cluster+rep10% does not reach it (p up to 4); cluster+rep20% does not reach it (p up to 4). No significance test: every hash run happened before every cluster run, so timing drift cannot be told apart from a strategy difference (see Experiment 9).
- **8 shards, recall exactly 0.97:** hash 198 QPS; cluster does not reach it (p up to 4); cluster+rep10% does not reach it (p up to 4); cluster+rep20% does not reach it (p up to 4). No significance test: every hash run happened before every cluster run, so timing drift cannot be told apart from a strategy difference (see Experiment 9).
- **8 shards, p=1, rep10%:** recall 0.607 -> 0.633 (+0.026) for 1.10x storage; QPS 1,115 -> 1,052.
- **8 shards, p=1, rep20%:** recall 0.607 -> 0.657 (+0.050) for 1.20x storage; QPS 1,115 -> 1,098.

## Throughput at exactly the target recall

Each cell: queries per second on that strategy's best recall-vs-speed curve at exactly the target, and the ratio to hash at the same recall.

| N | target | hash | cluster | cluster+rep10% | cluster+rep20% |
|---|---|---|---|---|---|
| 2 | 0.80 | >= 857 | 1,108 (<= 1.29x hash) | >= 1,206 (?x hash, both are lower bounds) | >= 1,183 (?x hash, both are lower bounds) |
| 2 | 0.90 | >= 857 | 796 (<= 0.93x hash) | 861 (<= 1.00x hash) | 931 (<= 1.09x hash) |
| 2 | 0.95 | 809 | 698 (0.86x hash) | 728 (0.90x hash) | 758 (0.94x hash) |
| 2 | 0.99 | 706 | not reached | not reached | not reached |
| 4 | 0.80 | >= 424 | 655 (<= 1.55x hash) | 779 (<= 1.84x hash) | 857 (<= 2.02x hash) |
| 4 | 0.90 | >= 424 | 496 (<= 1.17x hash) | 553 (<= 1.31x hash) | 610 (<= 1.44x hash) |
| 4 | 0.95 | 416 | 434 (1.04x hash) | 456 (1.09x hash) | 470 (1.13x hash) |
| 4 | 0.99 | 349 | 354 (1.01x hash) | 347 (0.99x hash) | 330 (0.95x hash) |
| 8 | 0.80 | >= 206 | 494 (<= 2.40x hash) | 560 (<= 2.72x hash) | 594 (<= 2.88x hash) |
| 8 | 0.90 | >= 206 | 318 (<= 1.54x hash) | 357 (<= 1.74x hash) | 393 (<= 1.91x hash) |
| 8 | 0.95 | >= 206 | not reached | not reached | not reached |
| 8 | 0.99 | 180 | not reached | not reached | not reached |

![Recall vs throughput](plots/exp8_recall_vs_qps.png)

Points further right find more true neighbours; points higher serve more queries per second. Each line is a strategy's best curve; points are measured settings with 95% error bars (faint when another setting of the same strategy beats them on both axes). Dotted lines mark recall 0.90 and 0.95. Only hash and plain cluster points on the curve are labelled.

## Descriptive: fastest measured setting that reaches each target

The fastest measured setting whose average recall reaches the target, the recall it actually achieved, and its throughput relative to hash's fastest such setting. Not a fair comparison on its own: hash is often well above the target.

| N | target | hash | cluster | cluster+rep10% | cluster+rep20% |
|---|---|---|---|---|---|
| 2 | >= 0.80 | ef=16: 857 QPS (recall 0.934) | p=2: 640 QPS (recall 0.987), 0.75x hash | p=1: 1,206 QPS (recall 0.822), 1.41x hash | p=1: 1,183 QPS (recall 0.853), 1.38x hash |
| 2 | >= 0.90 | ef=16: 857 QPS (recall 0.934) | p=2: 640 QPS (recall 0.987), 0.75x hash | p=2: 652 QPS (recall 0.988), 0.76x hash | p=2: 664 QPS (recall 0.988), 0.77x hash |
| 2 | >= 0.95 | ef=64: 759 QPS (recall 0.988) | p=2: 640 QPS (recall 0.987), 0.84x hash | p=2: 652 QPS (recall 0.988), 0.86x hash | p=2: 664 QPS (recall 0.988), 0.87x hash |
| 2 | >= 0.99 | ef=128: 631 QPS (recall 0.994) | not reached | not reached | not reached |
| 4 | >= 0.80 | ef=16: 424 QPS (recall 0.947) | p=2: 560 QPS (recall 0.849), 1.32x hash | p=2: 629 QPS (recall 0.872), 1.49x hash | p=2: 643 QPS (recall 0.891), 1.52x hash |
| 4 | >= 0.90 | ef=16: 424 QPS (recall 0.947) | p=3: 452 QPS (recall 0.943), 1.07x hash | p=3: 450 QPS (recall 0.954), 1.06x hash | p=3: 445 QPS (recall 0.962), 1.05x hash |
| 4 | >= 0.95 | ef=64: 355 QPS (recall 0.994) | p=4: 351 QPS (recall 0.992), 0.99x hash | p=3: 450 QPS (recall 0.954), 1.27x hash | p=3: 445 QPS (recall 0.962), 1.25x hash |
| 4 | >= 0.99 | ef=64: 355 QPS (recall 0.994) | p=4: 351 QPS (recall 0.992), 0.99x hash | p=4: 340 QPS (recall 0.993), 0.96x hash | p=4: 320 QPS (recall 0.994), 0.90x hash |
| 8 | >= 0.80 | ef=16: 206 QPS (recall 0.961) | p=3: 377 QPS (recall 0.857), 1.83x hash | p=3: 400 QPS (recall 0.874), 1.94x hash | p=2: 575 QPS (recall 0.810), 2.80x hash |
| 8 | >= 0.90 | ef=16: 206 QPS (recall 0.961) | p=4: 311 QPS (recall 0.906), 1.51x hash | p=4: 334 QPS (recall 0.917), 1.62x hash | p=4: 321 QPS (recall 0.931), 1.56x hash |
| 8 | >= 0.95 | ef=16: 206 QPS (recall 0.961) | not reached | not reached | not reached |
| 8 | >= 0.99 | ef=64: 171 QPS (recall 0.997) | not reached | not reached | not reached |

## Every setting with 95% confidence intervals

| N | family | setting | recall@10 [95% CI] | p50 ms [95% CI] | p99 ms [95% CI] | QPS [95% CI] | shards asked | stored copies | runs | queries |
|---|---|---|---|---|---|---|---|---|---|---|
| 2 | hash | ef=16 | 0.934 [0.926, 0.942] | 2.48 [2.46, 2.49] | 4.95 [4.68, 5.22] | 857 [642, 1073] | 2.0 | 1.0 | 5 | 997 |
| 2 | hash | ef=32 | 0.970 [0.964, 0.975] | 2.76 [2.64, 2.87] | 5.81 [4.97, 6.66] | 753 [484, 1022] | 2.0 | 1.0 | 5 | 997 |
| 2 | hash | ef=64 | 0.988 [0.985, 0.991] | 2.96 [2.81, 3.12] | 6.47 [5.12, 7.82] | 759 [717, 801] | 2.0 | 1.0 | 5 | 997 |
| 2 | hash | ef=128 | 0.994 [0.992, 0.996] | 3.36 [3.19, 3.53] | 8.18 [2.21, 14.15] | 631 [625, 638] | 2.0 | 1.0 | 5 | 997 |
| 2 | cluster | p=1 | 0.783 [0.767, 0.799] | 2.12 [2.07, 2.17] | 4.54 [3.82, 5.26] | 1186 [947, 1425] | 1.0 | 1.0 | 5 | 997 |
| 2 | cluster | p=2 | 0.987 [0.984, 0.990] | 3.33 [3.24, 3.43] | 7.30 [5.78, 8.82] | 640 [568, 711] | 2.0 | 1.0 | 5 | 997 |
| 2 | cluster+rep10% | p=1 | 0.822 [0.807, 0.836] | 2.12 [2.09, 2.15] | 4.14 [3.90, 4.39] | 1206 [1166, 1246] | 1.0 | 1.1 | 5 | 997 |
| 2 | cluster+rep10% | p=2 | 0.988 [0.985, 0.990] | 3.35 [3.13, 3.58] | 6.52 [5.62, 7.42] | 652 [613, 691] | 2.0 | 1.1 | 5 | 997 |
| 2 | cluster+rep20% | p=1 | 0.853 [0.840, 0.866] | 2.18 [2.06, 2.30] | 7.74 [0.00, 17.41] | 1183 [1056, 1309] | 1.0 | 1.2 | 5 | 997 |
| 2 | cluster+rep20% | p=2 | 0.988 [0.985, 0.991] | 3.31 [3.26, 3.36] | 6.52 [5.67, 7.37] | 664 [635, 693] | 2.0 | 1.2 | 5 | 997 |
| 4 | hash | ef=16 | 0.947 [0.941, 0.954] | 4.90 [4.64, 5.15] | 10.01 [8.37, 11.65] | 424 [385, 462] | 4.0 | 1.0 | 5 | 997 |
| 4 | hash | ef=32 | 0.979 [0.975, 0.983] | 4.79 [4.43, 5.15] | 8.89 [6.38, 11.39] | 344 [276, 412] | 4.0 | 1.0 | 5 | 997 |
| 4 | hash | ef=64 | 0.994 [0.992, 0.995] | 5.56 [4.87, 6.25] | 10.75 [7.02, 14.49] | 355 [333, 376] | 4.0 | 1.0 | 5 | 997 |
| 4 | hash | ef=128 | 0.998 [0.998, 0.999] | 5.67 [5.52, 5.82] | 9.70 [8.73, 10.66] | 271 [190, 352] | 4.0 | 1.0 | 5 | 997 |
| 4 | cluster | p=1 | 0.669 [0.651, 0.686] | 2.19 [1.99, 2.39] | 4.34 [3.98, 4.70] | 1189 [1129, 1249] | 1.0 | 1.0 | 5 | 997 |
| 4 | cluster | p=2 | 0.849 [0.836, 0.862] | 3.47 [3.22, 3.71] | 8.40 [6.00, 10.80] | 560 [206, 915] | 2.0 | 1.0 | 5 | 997 |
| 4 | cluster | p=3 | 0.943 [0.935, 0.950] | 4.99 [4.57, 5.42] | 11.42 [4.56, 18.29] | 452 [435, 468] | 3.0 | 1.0 | 5 | 997 |
| 4 | cluster | p=4 | 0.992 [0.990, 0.994] | 5.88 [5.77, 6.00] | 9.96 [9.25, 10.68] | 351 [339, 362] | 4.0 | 1.0 | 5 | 997 |
| 4 | cluster+rep10% | p=1 | 0.702 [0.684, 0.718] | 2.19 [2.00, 2.38] | 4.35 [3.76, 4.95] | 1158 [1100, 1216] | 1.0 | 1.1 | 5 | 997 |
| 4 | cluster+rep10% | p=2 | 0.872 [0.860, 0.883] | 3.46 [3.16, 3.76] | 6.78 [5.69, 7.87] | 629 [532, 726] | 2.0 | 1.1 | 5 | 997 |
| 4 | cluster+rep10% | p=3 | 0.954 [0.948, 0.960] | 4.68 [4.42, 4.93] | 9.92 [6.80, 13.04] | 450 [437, 462] | 3.0 | 1.1 | 5 | 997 |
| 4 | cluster+rep10% | p=4 | 0.993 [0.991, 0.995] | 6.05 [5.77, 6.33] | 10.88 [7.38, 14.38] | 340 [324, 356] | 4.0 | 1.1 | 5 | 997 |
| 4 | cluster+rep20% | p=1 | 0.730 [0.714, 0.746] | 2.20 [2.06, 2.35] | 4.14 [3.70, 4.57] | 1146 [1049, 1243] | 1.0 | 1.2 | 5 | 997 |
| 4 | cluster+rep20% | p=2 | 0.891 [0.881, 0.902] | 3.30 [3.25, 3.34] | 6.19 [5.55, 6.82] | 643 [610, 677] | 2.0 | 1.2 | 5 | 997 |
| 4 | cluster+rep20% | p=3 | 0.962 [0.957, 0.968] | 4.85 [4.55, 5.15] | 8.67 [7.06, 10.28] | 445 [432, 457] | 3.0 | 1.2 | 5 | 997 |
| 4 | cluster+rep20% | p=4 | 0.994 [0.991, 0.995] | 5.98 [5.94, 6.02] | 10.25 [8.64, 11.86] | 320 [235, 405] | 4.0 | 1.2 | 5 | 997 |
| 8 | hash | ef=16 | 0.961 [0.956, 0.967] | 10.18 [9.87, 10.49] | 20.27 [13.23, 27.32] | 206 [195, 217] | 8.0 | 1.0 | 5 | 997 |
| 8 | hash | ef=32 | 0.987 [0.984, 0.989] | 9.51 [9.46, 9.56] | 13.83 [12.57, 15.09] | 186 [160, 211] | 8.0 | 1.0 | 5 | 997 |
| 8 | hash | ef=64 | 0.997 [0.995, 0.998] | 10.35 [9.96, 10.74] | 16.36 [14.75, 17.97] | 171 [165, 178] | 8.0 | 1.0 | 5 | 997 |
| 8 | hash | ef=128 | 0.999 [0.999, 1.000] | 11.53 [11.19, 11.87] | 23.42 [13.54, 33.30] | 142 [133, 151] | 8.0 | 1.0 | 5 | 997 |
| 8 | cluster | p=1 | 0.607 [0.588, 0.625] | 2.07 [1.97, 2.16] | 4.48 [4.18, 4.79] | 1115 [1061, 1169] | 1.0 | 1.0 | 5 | 997 |
| 8 | cluster | p=2 | 0.766 [0.751, 0.781] | 3.19 [3.13, 3.25] | 6.28 [5.76, 6.79] | 603 [550, 656] | 2.0 | 1.0 | 5 | 997 |
| 8 | cluster | p=3 | 0.857 [0.846, 0.869] | 4.56 [4.32, 4.81] | 8.46 [7.72, 9.20] | 377 [169, 585] | 3.0 | 1.0 | 5 | 997 |
| 8 | cluster | p=4 | 0.906 [0.896, 0.916] | 5.87 [5.67, 6.07] | 10.27 [8.89, 11.65] | 311 [267, 355] | 4.0 | 1.0 | 5 | 997 |
| 8 | cluster+rep10% | p=1 | 0.633 [0.615, 0.651] | 2.24 [2.09, 2.39] | 5.46 [3.15, 7.76] | 1052 [953, 1151] | 1.0 | 1.1 | 5 | 997 |
| 8 | cluster+rep10% | p=2 | 0.791 [0.776, 0.805] | 3.40 [3.14, 3.66] | 6.66 [6.36, 6.96] | 590 [537, 643] | 2.0 | 1.1 | 5 | 997 |
| 8 | cluster+rep10% | p=3 | 0.874 [0.863, 0.885] | 5.37 [5.06, 5.67] | 13.24 [6.38, 20.10] | 400 [282, 518] | 3.0 | 1.1 | 5 | 997 |
| 8 | cluster+rep10% | p=4 | 0.917 [0.908, 0.926] | 6.68 [5.35, 8.01] | 18.61 [3.50, 33.73] | 334 [328, 340] | 4.0 | 1.1 | 5 | 997 |
| 8 | cluster+rep20% | p=1 | 0.657 [0.638, 0.675] | 2.22 [2.08, 2.36] | 4.59 [4.08, 5.09] | 1098 [1057, 1140] | 1.0 | 1.2 | 5 | 997 |
| 8 | cluster+rep20% | p=2 | 0.810 [0.797, 0.823] | 3.21 [3.14, 3.28] | 6.58 [5.59, 7.57] | 575 [514, 637] | 2.0 | 1.2 | 5 | 997 |
| 8 | cluster+rep20% | p=3 | 0.891 [0.880, 0.901] | 4.64 [4.51, 4.77] | 9.00 [8.32, 9.67] | 421 [396, 446] | 3.0 | 1.2 | 5 | 997 |
| 8 | cluster+rep20% | p=4 | 0.931 [0.923, 0.939] | 6.11 [5.77, 6.45] | 11.79 [9.08, 14.50] | 321 [302, 340] | 4.0 | 1.2 | 5 | 997 |

## The same equal-recall view on the earlier runs

Hash has a single setting here (efSearch 64), so its row is one point, and its value at any lower target is only a lower bound.

### laptop, Experiment 3 (3 repeats)

| N | target | hash | cluster |
|---|---|---|---|
| 2 | 0.80 | >= 866 | 1,270 (<= 1.47x hash) |
| 2 | 0.90 | >= 866 | 967 (<= 1.12x hash) |
| 2 | 0.95 | >= 866 | 864 (<= 1.00x hash) |
| 2 | 0.99 | not reached | not reached |
| 4 | 0.80 | >= 378 | 813 (<= 2.15x hash) |
| 4 | 0.90 | >= 378 | 587 (<= 1.55x hash) |
| 4 | 0.95 | >= 378 | 486 (<= 1.28x hash) |
| 4 | 0.99 | >= 378 | 388 (<= 1.02x hash) |
| 8 | 0.80 | >= 190 | 535 (<= 2.82x hash) |
| 8 | 0.90 | >= 190 | 373 (<= 1.97x hash) |
| 8 | 0.95 | >= 190 | not reached |
| 8 | 0.99 | >= 190 | not reached |

- **2 shards, recall exactly 0.90:** hash at least 866 QPS (its cheapest setting is already above the target); cluster <= 1.12x hash. No significance test: hash was measured at one setting only and the runs were not interleaved.
- **2 shards, recall exactly 0.95:** hash at least 866 QPS (its cheapest setting is already above the target); cluster <= 1.00x hash. No significance test: hash was measured at one setting only and the runs were not interleaved.
- **2 shards, recall exactly 0.97:** hash at least 866 QPS (its cheapest setting is already above the target); cluster <= 0.96x hash. No significance test: hash was measured at one setting only and the runs were not interleaved.
- **4 shards, recall exactly 0.90:** hash at least 378 QPS (its cheapest setting is already above the target); cluster <= 1.55x hash. No significance test: hash was measured at one setting only and the runs were not interleaved.
- **4 shards, recall exactly 0.95:** hash at least 378 QPS (its cheapest setting is already above the target); cluster <= 1.28x hash. No significance test: hash was measured at one setting only and the runs were not interleaved.
- **4 shards, recall exactly 0.97:** hash at least 378 QPS (its cheapest setting is already above the target); cluster <= 1.14x hash. No significance test: hash was measured at one setting only and the runs were not interleaved.
- **8 shards, recall exactly 0.90:** hash at least 190 QPS (its cheapest setting is already above the target); cluster <= 1.97x hash. No significance test: hash was measured at one setting only and the runs were not interleaved.
- **8 shards, recall exactly 0.95:** hash at least 190 QPS (its cheapest setting is already above the target); cluster does not reach it (p up to 4). No significance test: hash was measured at one setting only and the runs were not interleaved.
- **8 shards, recall exactly 0.97:** hash at least 190 QPS (its cheapest setting is already above the target); cluster does not reach it (p up to 4). No significance test: hash was measured at one setting only and the runs were not interleaved.

![laptop, Experiment 3 (3 repeats)](plots/exp8_earlier_exp3_eight_shards.png)
