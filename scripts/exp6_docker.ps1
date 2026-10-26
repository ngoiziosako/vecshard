# Experiment 6: shards in Docker containers (closer to separate machines).
# Each shard runs in its own container pinned to its own CPU core, with a real
# network stack between containers, and PostgreSQL in its own container.
# NEEDS Docker Desktop (see docker\DOCKER_SETUP.txt). Not run automatically.
# Same settings as the matching local runs, so results compare directly.
# Output: results\exp6_docker\
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$py = ".\.venv\Scripts\python.exe"
# Docker Desktop may be installed per user and not be on PATH in older windows.
$docker = (Get-Command docker -ErrorAction SilentlyContinue).Source
if (-not $docker) { $docker = "$env:LOCALAPPDATA\Programs\DockerDesktop\resources\bin\docker.exe" }
& $docker version | Out-Null
# Start clean: run_benchmark.py refuses to write runs that already exist.
Remove-Item -Recurse -Force "results\exp6_docker" -ErrorAction SilentlyContinue
& $py docker\gen_compose.py --shards 4 --cpus-per-shard 1
& $docker compose -f docker\docker-compose.yml up -d --build
try {
    & $docker compose -f docker\docker-compose.yml run --rm bench python scripts/run_benchmark.py `
        --mode external --dataset msmarco --backend faiss `
        --pg-dsn "postgresql://postgres:postgres@postgres:5432/vecshard_{shard}" `
        --sizes 100000 --nodes 2 4 --strategies hash cluster --probes 1 2 3 `
        --workloads uniform --repeats 3 --queries 1000 --no-drift --out exp6_docker
} finally {
    & $docker compose -f docker\docker-compose.yml down
}
& $py scripts\plot_results.py --out exp6_docker
& $py scripts\summarize.py --out exp6_docker
"EXP6 DONE $(Get-Date -Format HH:mm:ss)"
