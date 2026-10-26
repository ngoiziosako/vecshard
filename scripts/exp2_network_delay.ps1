# Experiment 2: simulated network delay.
# Question: on a real network, how does hash's "ask every shard" cost grow?
# Three network conditions, applied to every shard call:
#   none    : 0 ms                       (all shards on one laptop, as before)
#   steady  : +2 ms fixed                (every call pays the same)
#   busy    : +1 ms fixed + random, average 2 ms, exponential (most calls fast, a few slow)
# Shards: 2, 4, 8. 100K MS MARCO vectors. FAISS search + PostgreSQL storage.
# Output: results\exp2_network_delay\
$ErrorActionPreference = "Continue"
Set-Location (Split-Path $PSScriptRoot -Parent)
$py = ".\.venv\Scripts\python.exe"
$out = "exp2_network_delay"
Remove-Item -Recurse -Force "results\$out" -ErrorAction SilentlyContinue
foreach ($net in @(@(0,0), @(2,0), @(1,2))) {
    & $py scripts\run_benchmark.py --dataset msmarco --backend faiss --sizes 100000 --nodes 2 4 8 `
        --strategies hash cluster --probes 1 2 3 --workloads uniform --repeats 3 --queries 1000 `
        --no-drift --delay-ms $net[0] --jitter-ms $net[1] --out $out
}
"EXP2 DONE $(Get-Date -Format HH:mm:ss)"
