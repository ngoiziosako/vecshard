# Experiment 9: the careful rerun of Experiment 8 (fair comparison at equal recall).
# What it fixes compared with Experiment 8 (see PROJECT_LOG section 17):
#   - Run order: in Exp 8 every hash run came before every cluster run, so a laptop
#     slowdown would look like a strategy difference. Here the work is split into
#     3 rounds; inside each round the six blocks (hash / cluster x 2, 4, 8 shards)
#     run in a random order (fixed seed, so it is reproducible).
#   - Layout variation: each round trains k-means with a different seed (42, 43, 44),
#     so the results include "a different but equally valid layout", not just one.
#   - Cluster gets its own speed knob too: efSearch 16 and 64 (hash: 16, 32, 64, 128).
#   - Cluster may ask up to ALL N shards (p = 1..N), so "not reached" is not a grid limit.
#   - Boundary replication 0% and 20% (10% dropped to keep the run near 2 hours).
# Per round: 2 latency repeats x 1,000 queries and 1 throughput measurement at 16 clients
# per setting. Over 3 rounds: 6 latency runs and 3 throughput values per setting.
# 100K MS MARCO vectors, FAISS HNSW per shard + PostgreSQL storage, uniform queries.
# Output: results\exp9_fair_rerun\   Log: results\exp9.log   (about 2 hours)
# Resume after an interruption (keeps the folder, runs only the given rounds):
#   powershell -ExecutionPolicy Bypass -File scripts\exp9_fair_rerun.ps1 -Rounds "1,2" -Keep
# A round must be run whole; set an interrupted round's partial rows aside first
# (as was done on 23 Oct: results\exp9_fair_rerun\_set_aside_round1_partial).
param([string]$Rounds = "0,1,2", [switch]$Keep)
# Rounds is text ("1,2") and split here: passed through "powershell -File", an int[]
# parameter turned "1,2" into the single number 12 (error 42 in PROJECT_LOG).
$RoundList = @($Rounds -split '[ ,;]+' | Where-Object { $_ -ne "" } | ForEach-Object { [int]$_ })
$ErrorActionPreference = "Continue"
Set-Location (Split-Path $PSScriptRoot -Parent)
$py = ".\.venv\Scripts\python.exe"
$out = "exp9_fair_rerun"
if (-not $Keep) { Remove-Item -Recurse -Force "results\$out" -ErrorAction SilentlyContinue }
"EXP9 START $(Get-Date -Format HH:mm:ss)  rounds: $($RoundList -join ',')  keep: $Keep"
$common = @("scripts\run_benchmark.py", "--dataset", "msmarco", "--backend", "faiss", "--sizes", "100000",
            "--workloads", "uniform", "--repeats", "2", "--queries", "1000", "--tp-repeats", "1",
            "--concurrency", "16", "--no-drift", "--out", $out)
$blocks = @(@("hash", 2), @("hash", 4), @("hash", 8), @("cluster", 2), @("cluster", 4), @("cluster", 8))
foreach ($round in $RoundList) {
    $idx = 0..($blocks.Count - 1) | Get-Random -Count $blocks.Count -SetSeed (100 + $round)
    "=== ROUND $round  order: $(($idx | ForEach-Object { "$($blocks[$_][0])-$($blocks[$_][1])" }) -join ', ')  $(Get-Date -Format HH:mm:ss)"
    foreach ($i in $idx) {
        $strategy, $n = $blocks[$i][0], $blocks[$i][1]
        $cmd = $common + @("--nodes", "$n", "--strategies", $strategy,
                            "--rep-offset", "$(2 * $round)", "--router-seed", "$(42 + $round)")
        if ($strategy -eq "hash") {
            $cmd += @("--ef-sweep", "16", "32", "64", "128")
        } else {
            $probes = 1..$n | ForEach-Object { "$_" }
            $cmd += @("--ef-sweep", "16", "64", "--replicate", "0", "0.2", "--probes") + $probes
        }
        "--- round $round $strategy N=$n $(Get-Date -Format HH:mm:ss)"
        & $py @cmd
        if ($LASTEXITCODE -ne 0) { "!!! block failed: round $round $strategy N=$n (exit $LASTEXITCODE)" }
    }
}
"EXP9 MEASUREMENTS DONE $(Get-Date -Format HH:mm:ss)"
& $py scripts\report_experiments.py
"EXP9 DONE $(Get-Date -Format HH:mm:ss)"
