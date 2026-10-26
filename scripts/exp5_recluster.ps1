# Experiment 5: re-cluster after new topics arrive.
# After 20K new-topic vectors (TREC-COVID) stream in, compare:
#   none        keep the old clusters
#   incremental learn new clusters from the recent data only; old ones stay put
#   full        re-run k-means on everything and re-partition
# Cost: k-means time, vectors that change shard, MB moved, rebuild time.
# Benefit: shard balance (CV) and recall on normal and new-topic queries.
# Hash is included as the reference (it never needs re-clustering).
# Output: results\exp5_recluster\
$ErrorActionPreference = "Continue"
Set-Location (Split-Path $PSScriptRoot -Parent)
$py = ".\.venv\Scripts\python.exe"
$out = "exp5_recluster"
Remove-Item -Recurse -Force "results\$out" -ErrorAction SilentlyContinue
& $py scripts\run_benchmark.py --dataset msmarco --backend faiss --sizes 100000 --nodes 4 8 `
    --strategies hash cluster --probes 2 --workloads uniform --repeats 1 --queries 1000 `
    --recluster none incremental full --out $out
"EXP5 DONE $(Get-Date -Format HH:mm:ss)"
