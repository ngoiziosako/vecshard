# Experiment 6b: rerun the 4-shard part of the Docker experiment.
# Why: in exp6, hash with 4 shards got slower with every repeat (p99 14 -> 29 -> 37 ms)
# and reached only 77 QPS, while the clustering runs right after it also slowed in
# their last repeat. That pattern suggests something else on the laptop was busy
# at the time. This rerun measures each throughput point 3 times to tell a real
# Docker effect from a one-off.
# Output: results\exp6_docker_rerun_n4\
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$py = ".\.venv\Scripts\python.exe"
$docker = (Get-Command docker -ErrorAction SilentlyContinue).Source
if (-not $docker) { $docker = "$env:LOCALAPPDATA\Programs\DockerDesktop\resources\bin\docker.exe" }
$out = "exp6_docker_rerun_n4"
Remove-Item -Recurse -Force "results\$out" -ErrorAction SilentlyContinue
& $py docker\gen_compose.py --shards 4 --cpus-per-shard 1
& $docker compose -f docker\docker-compose.yml up -d
try {
    & $docker compose -f docker\docker-compose.yml run --rm bench python scripts/run_benchmark.py `
        --mode external --dataset msmarco --backend faiss `
        --pg-dsn "postgresql://postgres:postgres@postgres:5432/vecshard_{shard}" `
        --sizes 100000 --nodes 4 --strategies hash cluster --probes 1 2 3 `
        --workloads uniform --repeats 3 --tp-repeats 3 --queries 1000 --no-drift --out $out
} finally {
    & $docker compose -f docker\docker-compose.yml down
}
"EXP6B DONE $(Get-Date -Format HH:mm:ss)"
