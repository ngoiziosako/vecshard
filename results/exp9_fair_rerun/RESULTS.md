# Experiment 9: careful rerun of the fair comparison

**Question.** The same as Experiment 8 - at the SAME recall, is clustering faster than hash? - measured more carefully, so the answer is reliable.

**What is different from Experiment 8.**
1. Run order: 3 rounds; inside each round the six blocks (hash / cluster on 2, 4, 8 shards) run in a random order, so a slowdown of the laptop cannot favour one strategy.
2. Layout variation: each round trains k-means with a different seed (42, 43, 44), so the intervals include the difference between equally valid layouts.
3. Cluster gets its own speed knob: efSearch 16 and 64 (hash: 16, 32, 64, 128).
4. Cluster may ask up to all N shards (p = 1..N), so "not reached" is a real result.
5. Boundary replication 0% and 20%.

**Setup.** 100K MS MARCO vectors, FAISS HNSW per shard + PostgreSQL storage, 2/4/8 shards on the laptop (8 shards share 4 CPU threads), uniform queries. Per setting: 6 latency runs of 1,000 queries (2 per round) and 3 throughput measurements at 16 clients (1 per round).

**How to read this (analysis version 3).** Throughput is first made non-increasing in efSearch and p for each strategy (doing more work cannot be faster; the rest is noise). The comparison table reads each strategy's best recall-vs-speed curve at exactly the target, interpolating the time per query. ">=" means even the cheapest tested setting is above the target, so its value is a lower bound; a ratio then gets "<=" or ">=", and "?" when both sides are lower bounds. The measured-settings table is descriptive only: it often compares hash at a recall well above the target.

**Rounds.** Each round used a fresh k-means layout and measured both strategies in a random order, so the round is the unit of repetition. Recall intervals include the variation between layouts; latency and QPS intervals use the round means. Strategies are compared round by round: each round gives one exact-target ratio. The primary comparisons, fixed in advance, are plain cluster vs hash at recall 0.95 and 0.97; "clearly" needs their Holm-corrected paired t-test (on log ratios) below 0.05 AND every round agreeing. Other lines (replication, recall 0.90) are exploratory, with uncorrected p-values. With 3 rounds only large, consistent differences can be shown. Hash does not depend on the k-means seed, so only its timing varies between rounds.

## What the numbers say

- **2 shards, recall exactly 0.90:** hash at least 617 QPS (its cheapest setting is already above the target); cluster <= 1.04x hash (rounds: 0.87, 1.01, 1.22; geometric mean 1.02x; one-sided paired test, uncorrected p = 0.584) - not shown to differ (hash is only a lower bound, so only a hash win could be shown); cluster+rep20% <= 1.03x hash (rounds: 0.98, 0.86, 1.26; geometric mean 1.02x; one-sided paired test, uncorrected p = 0.568) - not shown to differ (hash is only a lower bound, so only a hash win could be shown).
- **2 shards, recall exactly 0.95:** hash 617 QPS; cluster 0.90x hash (rounds: 0.81, 0.86, 1.10; geometric mean 0.91x; paired test, Holm-corrected p = 1.000) - **no clear difference**; cluster+rep20% 0.83x hash (rounds: 0.73, 0.73, 1.07; geometric mean 0.83x; paired test, uncorrected p = 0.284) - no clear difference.
- **2 shards, recall exactly 0.97:** hash 617 QPS; cluster 0.85x hash (rounds: 0.82, 0.78, 1.06; geometric mean 0.88x; paired test, Holm-corrected p = 1.000) - **no clear difference**; cluster+rep20% 0.76x hash (rounds: 0.60, 0.73, 1.04; geometric mean 0.77x; paired test, uncorrected p = 0.239) - no clear difference.
- **2 shards, p=1, rep20%:** recall 0.774 -> 0.848 (+0.073) for 1.20x storage; QPS 949 -> 872.
- **4 shards, recall exactly 0.90:** hash at least 340 QPS (its cheapest setting is already above the target); cluster <= 1.21x hash (rounds: 1.26, 1.15, 1.19; geometric mean 1.20x; one-sided paired test, uncorrected p = 0.990) - not shown to differ (hash is only a lower bound, so only a hash win could be shown); cluster+rep20% <= 1.46x hash (rounds: 1.48, 1.43, 1.43; geometric mean 1.44x; one-sided paired test, uncorrected p = 1.000) - not shown to differ (hash is only a lower bound, so only a hash win could be shown).
- **4 shards, recall exactly 0.95:** hash 339 QPS; cluster 0.97x hash (rounds: 1.02, 0.98, 0.93; geometric mean 0.98x; paired test, Holm-corrected p = 1.000) - **no clear difference**; cluster+rep20% 1.16x hash (rounds: 1.15, 1.12, 1.16; geometric mean 1.14x; paired test, uncorrected p = 0.005) - faster than hash (exploratory).
- **4 shards, recall exactly 0.97:** hash 328 QPS; cluster 0.95x hash (rounds: 0.94, 1.01, 0.95; geometric mean 0.96x; paired test, Holm-corrected p = 1.000) - **no clear difference**; cluster+rep20% 1.05x hash (rounds: 1.06, 1.10, 1.01; geometric mean 1.06x; paired test, uncorrected p = 0.144) - no clear difference.
- **4 shards, p=1, rep20%:** recall 0.654 -> 0.716 (+0.063) for 1.20x storage; QPS 905 -> 943.
- **8 shards, recall exactly 0.90:** hash at least 154 QPS (its cheapest setting is already above the target); cluster <= 1.64x hash (rounds: 1.70, 1.40, 1.40; geometric mean 1.50x; one-sided paired test, uncorrected p = 0.987) - not shown to differ (hash is only a lower bound, so only a hash win could be shown); cluster+rep20% <= 1.80x hash (rounds: 1.79, 1.80, 1.75; geometric mean 1.78x; one-sided paired test, uncorrected p = 1.000) - not shown to differ (hash is only a lower bound, so only a hash win could be shown).
- **8 shards, recall exactly 0.95:** hash at least 154 QPS (its cheapest setting is already above the target); cluster <= 1.19x hash (rounds: 0.94, 1.21, 1.22; geometric mean 1.12x; one-sided paired test, Holm-corrected p = 1.000) - not shown to differ (hash is only a lower bound, so only a hash win could be shown); cluster+rep20% <= 1.41x hash (rounds: 1.45, 1.36, 1.28; geometric mean 1.36x; one-sided paired test, uncorrected p = 0.993) - not shown to differ (hash is only a lower bound, so only a hash win could be shown).
- **8 shards, recall exactly 0.97:** hash 150 QPS; cluster 1.05x hash (rounds: 0.87, 1.08, 1.18; geometric mean 1.04x; paired test, Holm-corrected p = 1.000) - **no clear difference**; cluster+rep20% 1.26x hash (rounds: 1.26, 1.13, 1.38; geometric mean 1.25x; paired test, uncorrected p = 0.063) - no clear difference.
- **8 shards, p=1, rep20%:** recall 0.590 -> 0.641 (+0.051) for 1.20x storage; QPS 881 -> 801.

## Throughput at exactly the target recall

Each cell: queries per second on that strategy's best recall-vs-speed curve at exactly the target, and the ratio to hash at the same recall.

| N | target | hash | cluster | cluster+rep20% |
|---|---|---|---|---|
| 2 | 0.80 | >= 617 | 865 (<= 1.40x hash) | 832 (<= 1.35x hash) |
| 2 | 0.90 | >= 617 | 641 (<= 1.04x hash) | 639 (<= 1.03x hash) |
| 2 | 0.95 | 617 | 558 (0.90x hash) | 513 (0.83x hash) |
| 2 | 0.99 | 465 | not reached | not reached |
| 4 | 0.80 | >= 340 | 578 (<= 1.70x hash) | 695 (<= 2.05x hash) |
| 4 | 0.90 | >= 340 | 411 (<= 1.21x hash) | 495 (<= 1.46x hash) |
| 4 | 0.95 | 339 | 329 (0.97x hash) | 392 (1.16x hash) |
| 4 | 0.99 | 279 | 297 (1.06x hash) | 291 (1.04x hash) |
| 8 | 0.80 | >= 154 | 375 (<= 2.44x hash) | 429 (<= 2.79x hash) |
| 8 | 0.90 | >= 154 | 252 (<= 1.64x hash) | 276 (<= 1.80x hash) |
| 8 | 0.95 | >= 154 | 183 (<= 1.19x hash) | 216 (<= 1.41x hash) |
| 8 | 0.99 | 138 | 140 (1.02x hash) | 142 (1.03x hash) |

![Recall vs throughput](plots/exp9_recall_vs_qps.png)

Points further right find more true neighbours; points higher serve more queries per second. Each line is a strategy's best curve; points are measured settings with 95% error bars (faint when another setting of the same strategy beats them on both axes). Dotted lines mark recall 0.90 and 0.95. Only hash and plain cluster points on the curve are labelled.

## Descriptive: fastest measured setting that reaches each target

The fastest measured setting whose average recall reaches the target, the recall it actually achieved, and its throughput relative to hash's fastest such setting. Not a fair comparison on its own: hash is often well above the target.

| N | target | hash | cluster | cluster+rep20% |
|---|---|---|---|---|
| 2 | >= 0.80 | ef=32: 618 QPS (recall 0.971) | p=2 ef=16: 597 QPS (recall 0.928), 0.97x hash | p=1 ef=64: 872 QPS (recall 0.848), 1.41x hash |
| 2 | >= 0.90 | ef=32: 618 QPS (recall 0.971) | p=2 ef=16: 597 QPS (recall 0.928), 0.97x hash | p=2 ef=16: 555 QPS (recall 0.934), 0.90x hash |
| 2 | >= 0.95 | ef=32: 618 QPS (recall 0.971) | p=2 ef=64: 502 QPS (recall 0.988), 0.81x hash | p=2 ef=64: 436 QPS (recall 0.988), 0.70x hash |
| 2 | >= 0.99 | ef=128: 399 QPS (recall 0.995) | not reached | not reached |
| 4 | >= 0.80 | ef=16: 340 QPS (recall 0.948) | p=2 ef=16: 563 QPS (recall 0.811), 1.66x hash | p=2 ef=16: 601 QPS (recall 0.850), 1.77x hash |
| 4 | >= 0.90 | ef=16: 340 QPS (recall 0.948) | p=4 ef=16: 337 QPS (recall 0.942), 0.99x hash | p=3 ef=16: 437 QPS (recall 0.919), 1.28x hash |
| 4 | >= 0.95 | ef=32: 323 QPS (recall 0.980) | p=4 ef=64: 296 QPS (recall 0.992), 0.91x hash | p=3 ef=64: 379 QPS (recall 0.961), 1.17x hash |
| 4 | >= 0.99 | ef=64: 266 QPS (recall 0.994) | p=4 ef=64: 296 QPS (recall 0.992), 1.11x hash | p=4 ef=64: 283 QPS (recall 0.994), 1.06x hash |
| 8 | >= 0.80 | ef=16: 154 QPS (recall 0.962) | p=3 ef=16: 330 QPS (recall 0.819), 2.15x hash | p=2 ef=64: 426 QPS (recall 0.801), 2.77x hash |
| 8 | >= 0.90 | ef=16: 154 QPS (recall 0.962) | p=4 ef=64: 251 QPS (recall 0.901), 1.63x hash | p=5 ef=16: 234 QPS (recall 0.925), 1.52x hash |
| 8 | >= 0.95 | ef=16: 154 QPS (recall 0.962) | p=6 ef=64: 161 QPS (recall 0.963), 1.05x hash | p=5 ef=64: 214 QPS (recall 0.955), 1.39x hash |
| 8 | >= 0.99 | ef=64: 129 QPS (recall 0.997) | p=8 ef=64: 136 QPS (recall 0.993), 1.06x hash | p=8 ef=64: 131 QPS (recall 0.995), 1.01x hash |

## Every setting with 95% confidence intervals

| N | family | setting | recall@10 [95% CI] | p50 ms [95% CI] | p99 ms [95% CI] | QPS [95% CI] | shards asked | stored copies | runs | rounds | queries |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 2 | hash | ef=16 | 0.936 [0.928, 0.944] | 2.90 [2.29, 3.52] | 9.81 [0.00, 20.23] | 616 [267, 966] | 2.0 | 1.0 | 6 | 3 | 1000 |
| 2 | hash | ef=32 | 0.971 [0.966, 0.976] | 2.92 [2.52, 3.31] | 10.02 [0.00, 24.92] | 618 [422, 814] | 2.0 | 1.0 | 6 | 3 | 1000 |
| 2 | hash | ef=64 | 0.989 [0.985, 0.992] | 3.37 [3.01, 3.74] | 17.43 [0.00, 47.08] | 490 [454, 526] | 2.0 | 1.0 | 6 | 3 | 1000 |
| 2 | hash | ef=128 | 0.995 [0.993, 0.997] | 3.97 [3.16, 4.78] | 13.61 [3.31, 23.92] | 399 [332, 467] | 2.0 | 1.0 | 6 | 3 | 1000 |
| 2 | cluster | p=1 ef=16 | 0.731 [0.716, 0.747] | 2.06 [1.21, 2.91] | 6.28 [2.63, 9.93] | 1079 [720, 1438] | 1.0 | 1.0 | 6 | 3 | 1000 |
| 2 | cluster | p=1 ef=64 | 0.774 [0.760, 0.789] | 2.30 [1.61, 2.99] | 5.87 [3.31, 8.43] | 949 [690, 1208] | 1.0 | 1.0 | 6 | 3 | 1000 |
| 2 | cluster | p=2 ef=16 | 0.928 [0.918, 0.939] | 3.46 [2.35, 4.58] | 9.90 [7.31, 12.49] | 597 [394, 800] | 2.0 | 1.0 | 6 | 3 | 1000 |
| 2 | cluster | p=2 ef=64 | 0.988 [0.985, 0.991] | 3.92 [3.26, 4.57] | 12.13 [3.54, 20.71] | 502 [472, 531] | 2.0 | 1.0 | 6 | 3 | 1000 |
| 2 | cluster+rep20% | p=1 ef=16 | 0.798 [0.783, 0.813] | 2.08 [1.87, 2.30] | 11.68 [7.36, 15.99] | 792 [550, 1034] | 1.0 | 1.2 | 6 | 3 | 1000 |
| 2 | cluster+rep20% | p=1 ef=64 | 0.848 [0.836, 0.859] | 2.56 [1.96, 3.15] | 14.78 [0.00, 40.08] | 872 [789, 956] | 1.0 | 1.2 | 6 | 3 | 1000 |
| 2 | cluster+rep20% | p=2 ef=16 | 0.934 [0.925, 0.943] | 3.54 [2.55, 4.54] | 9.65 [6.88, 12.41] | 555 [524, 586] | 2.0 | 1.2 | 6 | 3 | 1000 |
| 2 | cluster+rep20% | p=2 ef=64 | 0.988 [0.985, 0.991] | 3.95 [3.08, 4.82] | 14.72 [0.00, 33.57] | 436 [160, 712] | 2.0 | 1.2 | 6 | 3 | 1000 |
| 4 | hash | ef=16 | 0.948 [0.941, 0.955] | 5.61 [4.64, 6.59] | 16.60 [7.10, 26.10] | 340 [288, 392] | 4.0 | 1.0 | 6 | 3 | 1000 |
| 4 | hash | ef=32 | 0.980 [0.976, 0.984] | 5.28 [4.75, 5.81] | 12.51 [9.12, 15.89] | 323 [271, 376] | 4.0 | 1.0 | 6 | 3 | 1000 |
| 4 | hash | ef=64 | 0.994 [0.992, 0.995] | 5.65 [5.55, 5.74] | 14.45 [6.06, 22.84] | 266 [118, 414] | 4.0 | 1.0 | 6 | 3 | 1000 |
| 4 | hash | ef=128 | 0.999 [0.998, 0.999] | 6.71 [6.57, 6.85] | 15.40 [11.63, 19.18] | 251 [231, 270] | 4.0 | 1.0 | 6 | 3 | 1000 |
| 4 | cluster | p=1 ef=16 | 0.627 [0.606, 0.648] | 1.95 [1.65, 2.25] | 5.74 [3.19, 8.29] | 1054 [943, 1165] | 1.0 | 1.0 | 6 | 3 | 1000 |
| 4 | cluster | p=1 ef=64 | 0.654 [0.631, 0.676] | 2.23 [1.95, 2.50] | 6.59 [1.87, 11.32] | 905 [806, 1003] | 1.0 | 1.0 | 6 | 3 | 1000 |
| 4 | cluster | p=2 ef=16 | 0.811 [0.799, 0.823] | 3.33 [2.76, 3.90] | 9.61 [5.09, 14.13] | 563 [365, 760] | 2.0 | 1.0 | 6 | 3 | 1000 |
| 4 | cluster | p=2 ef=64 | 0.849 [0.839, 0.859] | 3.57 [3.10, 4.03] | 9.21 [3.54, 14.88] | 480 [458, 502] | 2.0 | 1.0 | 6 | 3 | 1000 |
| 4 | cluster | p=3 ef=16 | 0.896 [0.888, 0.905] | 4.76 [4.36, 5.16] | 15.05 [9.20, 20.91] | 419 [399, 439] | 3.0 | 1.0 | 6 | 3 | 1000 |
| 4 | cluster | p=4 ef=16 | 0.942 [0.935, 0.949] | 6.27 [5.28, 7.27] | 28.80 [0.00, 78.15] | 337 [299, 375] | 4.0 | 1.0 | 6 | 3 | 1000 |
| 4 | cluster | p=3 ef=64 | 0.942 [0.936, 0.948] | 4.91 [4.48, 5.34] | 13.10 [0.12, 26.07] | 337 [254, 419] | 3.0 | 1.0 | 6 | 3 | 1000 |
| 4 | cluster | p=4 ef=64 | 0.992 [0.990, 0.994] | 6.48 [5.78, 7.18] | 13.49 [8.03, 18.96] | 296 [258, 333] | 4.0 | 1.0 | 6 | 3 | 1000 |
| 4 | cluster+rep20% | p=1 ef=16 | 0.687 [0.664, 0.709] | 1.95 [1.72, 2.17] | 11.27 [0.00, 26.46] | 990 [869, 1110] | 1.0 | 1.2 | 6 | 3 | 1000 |
| 4 | cluster+rep20% | p=1 ef=64 | 0.716 [0.695, 0.738] | 2.35 [1.76, 2.94] | 7.04 [0.42, 13.66] | 943 [864, 1022] | 1.0 | 1.2 | 6 | 3 | 1000 |
| 4 | cluster+rep20% | p=2 ef=16 | 0.850 [0.840, 0.861] | 3.28 [2.44, 4.12] | 15.19 [0.00, 51.47] | 601 [481, 721] | 2.0 | 1.2 | 6 | 3 | 1000 |
| 4 | cluster+rep20% | p=2 ef=64 | 0.888 [0.879, 0.897] | 3.60 [3.42, 3.77] | 8.66 [7.74, 9.59] | 541 [511, 572] | 2.0 | 1.2 | 6 | 3 | 1000 |
| 4 | cluster+rep20% | p=3 ef=16 | 0.919 [0.911, 0.927] | 4.55 [4.03, 5.07] | 10.06 [7.53, 12.59] | 437 [366, 507] | 3.0 | 1.2 | 6 | 3 | 1000 |
| 4 | cluster+rep20% | p=4 ef=16 | 0.950 [0.944, 0.956] | 5.88 [5.06, 6.71] | 16.02 [4.60, 27.45] | 344 [289, 398] | 4.0 | 1.2 | 6 | 3 | 1000 |
| 4 | cluster+rep20% | p=3 ef=64 | 0.961 [0.955, 0.966] | 4.95 [4.57, 5.33] | 10.62 [7.05, 14.20] | 379 [347, 411] | 3.0 | 1.2 | 6 | 3 | 1000 |
| 4 | cluster+rep20% | p=4 ef=64 | 0.994 [0.992, 0.995] | 7.10 [5.14, 9.07] | 29.64 [0.00, 103.43] | 283 [232, 334] | 4.0 | 1.2 | 6 | 3 | 1000 |
| 8 | hash | ef=16 | 0.962 [0.956, 0.967] | 11.54 [7.08, 16.00] | 31.70 [14.23, 49.18] | 154 [101, 206] | 8.0 | 1.0 | 6 | 3 | 1000 |
| 8 | hash | ef=32 | 0.987 [0.984, 0.990] | 11.14 [9.50, 12.78] | 24.84 [17.30, 32.39] | 143 [96, 190] | 8.0 | 1.0 | 6 | 3 | 1000 |
| 8 | hash | ef=64 | 0.997 [0.995, 0.998] | 11.99 [9.17, 14.81] | 55.22 [0.00, 130.60] | 129 [106, 152] | 8.0 | 1.0 | 6 | 3 | 1000 |
| 8 | hash | ef=128 | 0.999 [0.999, 1.000] | 13.30 [12.58, 14.02] | 110.48 [0.00, 349.87] | 100 [9, 190] | 8.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=1 ef=16 | 0.576 [0.552, 0.601] | 1.88 [1.64, 2.13] | 5.49 [0.00, 11.59] | 1002 [743, 1260] | 1.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=1 ef=64 | 0.590 [0.566, 0.614] | 2.13 [1.95, 2.30] | 4.42 [3.69, 5.15] | 881 [712, 1050] | 1.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=2 ef=16 | 0.737 [0.716, 0.758] | 3.18 [2.93, 3.42] | 10.15 [0.00, 21.80] | 571 [489, 653] | 2.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=2 ef=64 | 0.757 [0.737, 0.778] | 3.36 [3.06, 3.66] | 9.84 [0.72, 18.97] | 539 [466, 612] | 2.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=3 ef=16 | 0.819 [0.798, 0.840] | 4.42 [3.89, 4.96] | 15.03 [4.85, 25.21] | 330 [176, 484] | 3.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=3 ef=64 | 0.843 [0.823, 0.862] | 5.77 [3.42, 8.12] | 20.37 [0.00, 50.47] | 320 [229, 412] | 3.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=4 ef=16 | 0.874 [0.861, 0.887] | 6.71 [4.47, 8.94] | 18.51 [2.79, 34.22] | 280 [228, 332] | 4.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=4 ef=64 | 0.901 [0.890, 0.912] | 6.78 [4.34, 9.21] | 19.72 [1.35, 38.09] | 251 [209, 293] | 4.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=5 ef=16 | 0.907 [0.897, 0.917] | 8.11 [5.69, 10.54] | 21.82 [5.58, 38.05] | 215 [184, 247] | 5.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=6 ef=16 | 0.931 [0.924, 0.938] | 9.93 [4.70, 15.17] | 32.19 [0.00, 82.54] | 195 [91, 298] | 6.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=5 ef=64 | 0.937 [0.930, 0.944] | 8.58 [5.93, 11.23] | 23.34 [9.51, 37.17] | 212 [164, 260] | 5.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=7 ef=16 | 0.946 [0.940, 0.951] | 11.10 [6.03, 16.17] | 24.93 [14.30, 35.57] | 159 [112, 207] | 7.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=8 ef=16 | 0.958 [0.953, 0.963] | 12.75 [7.61, 17.89] | 31.29 [15.02, 47.57] | 152 [84, 221] | 8.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=6 ef=64 | 0.963 [0.958, 0.968] | 9.90 [7.04, 12.77] | 21.13 [15.10, 27.15] | 161 [54, 268] | 6.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=7 ef=64 | 0.980 [0.977, 0.983] | 11.95 [6.61, 17.30] | 36.56 [0.00, 79.48] | 153 [115, 192] | 7.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster | p=8 ef=64 | 0.993 [0.992, 0.995] | 13.49 [7.68, 19.31] | 33.78 [9.80, 57.76] | 136 [93, 179] | 8.0 | 1.0 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=1 ef=16 | 0.625 [0.601, 0.648] | 2.06 [1.51, 2.61] | 7.49 [4.73, 10.25] | 866 [550, 1182] | 1.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=1 ef=64 | 0.641 [0.618, 0.664] | 2.33 [1.65, 3.02] | 7.13 [2.58, 11.67] | 801 [494, 1107] | 1.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=2 ef=16 | 0.778 [0.760, 0.796] | 3.50 [2.53, 4.47] | 11.36 [9.80, 12.92] | 501 [314, 688] | 2.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=2 ef=64 | 0.801 [0.782, 0.820] | 3.72 [2.61, 4.83] | 9.69 [4.34, 15.04] | 426 [365, 487] | 2.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=3 ef=16 | 0.852 [0.837, 0.868] | 5.12 [2.52, 7.71] | 19.02 [0.00, 42.59] | 355 [240, 470] | 3.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=3 ef=64 | 0.878 [0.863, 0.894] | 5.58 [2.63, 8.53] | 16.14 [2.76, 29.53] | 325 [225, 424] | 3.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=4 ef=16 | 0.898 [0.888, 0.908] | 6.77 [3.86, 9.68] | 31.91 [0.00, 104.85] | 281 [185, 377] | 4.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=5 ef=16 | 0.925 [0.917, 0.932] | 8.55 [4.60, 12.49] | 37.25 [0.00, 108.10] | 234 [158, 310] | 5.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=4 ef=64 | 0.926 [0.917, 0.935] | 7.01 [4.15, 9.86] | 20.04 [4.71, 35.37] | 228 [101, 356] | 4.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=6 ef=16 | 0.943 [0.937, 0.949] | 8.79 [7.46, 10.12] | 20.79 [9.64, 31.94] | 199 [147, 250] | 6.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=7 ef=16 | 0.954 [0.948, 0.959] | 9.98 [8.78, 11.17] | 21.17 [19.69, 22.65] | 191 [169, 212] | 7.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=5 ef=64 | 0.955 [0.950, 0.960] | 8.76 [4.94, 12.57] | 22.29 [4.78, 39.80] | 214 [178, 250] | 5.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=8 ef=16 | 0.963 [0.958, 0.967] | 11.85 [9.75, 13.95] | 37.79 [2.98, 72.59] | 140 [38, 242] | 8.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=6 ef=64 | 0.974 [0.971, 0.978] | 9.52 [8.89, 10.15] | 22.23 [5.53, 38.93] | 182 [153, 212] | 6.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=7 ef=64 | 0.986 [0.983, 0.989] | 11.10 [9.68, 12.52] | 28.36 [6.31, 50.40] | 153 [146, 159] | 7.0 | 1.2 | 6 | 3 | 1000 |
| 8 | cluster+rep20% | p=8 ef=64 | 0.995 [0.994, 0.997] | 14.46 [5.82, 23.11] | 95.71 [0.00, 393.16] | 131 [103, 159] | 8.0 | 1.2 | 6 | 3 | 1000 |
