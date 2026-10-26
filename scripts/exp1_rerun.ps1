# Experiment 1: rerun the two odd results.
#   1a  FAISS search + PostgreSQL storage, 500K vectors, 2 shards, hash only
#       (earlier: skewed throughput 286 QPS vs 695 uniform - suspected one-off)
#   1b  pgvector search inside PostgreSQL, 100K vectors, 2 shards, hash only
#       (earlier: first index build 220 s vs 57-81 s for the others; p99 31 ms)
# Each throughput point is measured 3 times this time, so a one-off would show.
$ErrorActionPreference = "Continue"
Set-Location (Split-Path $PSScriptRoot -Parent)
$py = ".\.venv\Scripts\python.exe"
# Start clean: run_benchmark.py refuses to write runs that already exist.
foreach ($d in "exp1_rerun_faiss_500k_n2", "exp1_rerun_pgvector_100k_n2") {
    Remove-Item -Recurse -Force "results\$d" -ErrorAction SilentlyContinue
}

& $py scripts\run_benchmark.py --dataset msmarco --backend faiss --sizes 500000 --nodes 2 `
    --strategies hash --repeats 3 --tp-repeats 3 --queries 1000 --no-drift `
    --out exp1_rerun_faiss_500k_n2

& $py scripts\run_benchmark.py --dataset msmarco --backend pgvector --sizes 100000 --nodes 2 `
    --strategies hash --repeats 3 --tp-repeats 3 --queries 1000 --no-drift `
    --out exp1_rerun_pgvector_100k_n2

"EXP1 DONE $(Get-Date -Format HH:mm:ss)"
