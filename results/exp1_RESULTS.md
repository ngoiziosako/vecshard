# Experiment 1 - reruns of the odd results

## 1a. FAISS + PostgreSQL storage, 500K vectors, 2 shards, hash
Earlier, skewed queries reached only 286 QPS at 16 clients versus 695 for uniform. Rerun with each throughput point measured 3 times:

| workload | clients | before (1 run) | rerun median | rerun min-max |
|---|---|---|---|---|
| skewed | 1 | 245 | 218 | 200-277 |
| skewed | 4 | 441 | 615 | 606-622 |
| skewed | 16 | 286 | 679 | 677-688 |
| uniform | 1 | 263 | 293 | 269-298 |
| uniform | 4 | 664 | 628 | 584-646 |
| uniform | 16 | 695 | 676 | 633-694 |

Skewed 679 vs uniform 676 QPS at 16 clients. **The low skewed number was not reproduced in this rerun**, so use the rerun value. (One rerun cannot show what caused the earlier number.)

Latency (median of 3 runs):

| workload | recall | p50 | p99 |
|---|---|---|---|
| skewed | 0.989 | 3.382 | 6.891 |
| uniform | 0.986 | 3.12 | 7.185 |

## 1b. pgvector inside PostgreSQL, 100K vectors, 2 shards, hash
Index build: before **220 s**, rerun **86 s** (the other three builds in the original run took 57-81 s).

Tail latency (p99, ms) for each of the 3 repeats:

| workload | p99 before (3 runs) | p99 rerun (3 runs) | p50 rerun | recall |
|---|---|---|---|---|
| skewed | 10.1, 15.5, 10.4 | 10.4, 12.1, 11.5 | 5.50 | 0.988 |
| uniform | 49.9, 10.6, 31.0 | 9.3, 9.1, 10.5 | 5.34 | 0.990 |
