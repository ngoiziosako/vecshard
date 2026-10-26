# Experiment 3: eight shards.
# Question: does the trade-off get stronger as the cluster grows from 2 to 4 to 8 shards?
# Note: the laptop has 4 CPU threads, so 8 shard processes share them (see report).
# 100K MS MARCO vectors, both workloads, new-topic (drift) test included.
# Output: results\exp3_eight_shards\
$ErrorActionPreference = "Continue"
Set-Location (Split-Path $PSScriptRoot -Parent)
$py = ".\.venv\Scripts\python.exe"
$out = "exp3_eight_shards"
Remove-Item -Recurse -Force "results\$out" -ErrorAction SilentlyContinue
& $py scripts\run_benchmark.py --dataset msmarco --backend faiss --sizes 100000 --nodes 2 4 8 `
    --strategies hash cluster --probes 1 2 3 4 --workloads uniform skewed --repeats 3 --queries 1000 `
    --out $out
"EXP3 DONE $(Get-Date -Format HH:mm:ss)"
