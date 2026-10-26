# Experiment 8: fair comparison at equal recall (+ boundary replication, + confidence intervals).
# Question: at the SAME recall, which partitioning is faster? Can storing border vectors twice
# fix cluster's low recall at p=1?
#   Part A: hash with its own speed/quality curve (HNSW efSearch 16, 32, 64, 128).
#   Part B: cluster p=1..4 with boundary replication 0%, 10%, 20% (efSearch 64).
# 100K MS MARCO vectors, FAISS + PostgreSQL storage, 2/4/8 shards, uniform queries,
# 5 repeats x 1,000 queries, throughput at 1/4/16 clients measured 3 times.
# Output: results\exp8_fair_comparison\  (about 2 hours)
$ErrorActionPreference = "Continue"
Set-Location (Split-Path $PSScriptRoot -Parent)
$py = ".\.venv\Scripts\python.exe"
$out = "exp8_fair_comparison"
Remove-Item -Recurse -Force "results\$out" -ErrorAction SilentlyContinue
"EXP8 START $(Get-Date -Format HH:mm:ss)"
& $py scripts\run_benchmark.py --dataset msmarco --backend faiss --sizes 100000 --nodes 2 4 8 `
    --strategies hash --ef-sweep 16 32 64 128 --workloads uniform --repeats 5 --queries 1000 `
    --tp-repeats 3 --no-drift --out $out
"EXP8 PART A DONE $(Get-Date -Format HH:mm:ss)"
& $py scripts\run_benchmark.py --dataset msmarco --backend faiss --sizes 100000 --nodes 2 4 8 `
    --strategies cluster --probes 1 2 3 4 --replicate 0 0.1 0.2 --workloads uniform --repeats 5 `
    --queries 1000 --tp-repeats 3 --no-drift --out $out
"EXP8 PART B DONE $(Get-Date -Format HH:mm:ss)"
& $py scripts\report_experiments.py
"EXP8 DONE $(Get-Date -Format HH:mm:ss)"
