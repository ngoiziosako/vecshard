# Experiment 4: adaptive probing.
# Rule: ask the nearest shard first. If other shards' nearest cluster centres are
# almost as close to the query as the 10th answer found so far (within a margin),
# ask those shards too, in one second round. Bigger margin = asks more often.
# Margins 0.10-0.30 come from scripts\calibrate_adaptive.py (held-out queries).
# Compared with hash and fixed cluster p=1,2,3, with no delay and with a busy network
# (a second round costs a second network trip).
# Output: results\exp4_adaptive_probing\
$ErrorActionPreference = "Continue"
Set-Location (Split-Path $PSScriptRoot -Parent)
$py = ".\.venv\Scripts\python.exe"
$out = "exp4_adaptive_probing"
Remove-Item -Recurse -Force "results\$out" -ErrorAction SilentlyContinue
foreach ($net in @(@(0,0), @(1,2))) {
    & $py scripts\run_benchmark.py --dataset msmarco --backend faiss --sizes 100000 --nodes 4 8 `
        --strategies hash cluster adaptive --probes 1 2 3 --adaptive-margins 0.1 0.15 0.2 0.25 0.3 `
        --workloads uniform --repeats 3 --queries 1000 --no-drift `
        --delay-ms $net[0] --jitter-ms $net[1] --out $out
}
"EXP4 DONE $(Get-Date -Format HH:mm:ss)"
