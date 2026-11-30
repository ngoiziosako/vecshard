# Experiment 10: Experiment 9 again, with the weaknesses the 23 Oct review found removed
# (docs/REVIEW_2026-10-23.md, sections 1B and 3). Experiment 9's script and results are
# left untouched; this writes to its own folder.
#
# What is different from Experiment 9:
#   - Run order: each round's block order is an independent random permutation drawn with
#     numpy (seed 1000 + round) and SAVED to block_order.csv. Exp 9 used PowerShell's
#     Get-Random with consecutive seeds, which put cluster-2 last in every round.
#   - Rounds: 10 by default (Exp 9: 3), each with its own k-means layout (seed 42 + round).
#     The published Experiment 10 used 5 rounds (0-4) with -NoReplication; the plan's
#     Changes section (docs\EXP10_ANALYSIS_PLAN.md) records why.
#   - Same efSearch grid for both strategies (16 32 64 128), and hash also gets 10 and 12,
#     so hash has real measurements below recall 0.95 at 8 shards. (10 is the lowest
#     value that means anything: efSearch can never be below k = 10.)
#   - No PostgreSQL (--no-pg): no database writes left over from the load while measuring.
#   - After each load: 10 s pause, then unrecorded queries to every shard (--settle-s).
#   - Settings inside a block are measured in a random order (--shuffle-settings), so the
#     same setting is not always the first one after a load.
#   - Each query's summed index time is recorded (sum_index_ms in runs\*.csv), to separate
#     search work from the fixed cost of a shard call.
#   - Refuses to start on battery: Exp 9 lost a round to that (about 40% slower).
#   - Analysis fixed in advance (docs\EXP10_ANALYSIS_PLAN.md): the convex hull is primary.
#
# Per round: 2 latency repeats x 1,000 queries and 1 throughput measurement at 16 clients
# per setting. 100K MS MARCO vectors, FAISS HNSW per shard, uniform queries.
#
# Time: the cluster blocks now have twice as many settings as in Exp 9 (4 efSearch values,
# not 2). Expect roughly 1.5 hours per round - measure round 0 before planning the rest.
# With -NoReplication the cluster blocks halve again.
#
# Usage (from the project folder):
#   powershell -ExecutionPolicy Bypass -File scripts\exp10_fair_rerun.ps1 *> results\exp10.log
# In sessions (a round must be run whole; -Keep keeps what is already there):
#   ... -File scripts\exp10_fair_rerun.ps1 -Rounds "0,1,2"
#   ... -File scripts\exp10_fair_rerun.ps1 -Rounds "3,4,5,6" -Keep
# If a round is interrupted, move its partial rows out of the folder before rerunning it
# (as was done for Exp 9); run_benchmark.py refuses to write over existing runs.
param([string]$Rounds = "0,1,2,3,4,5,6,7,8,9", [switch]$Keep, [switch]$NoReplication,
      [switch]$AllowBattery, [string]$Out = "exp10_fair_rerun")
# Rounds is text and split here: through "powershell -File", an int[] parameter turned
# "1,2" into the single number 12 (error 42 in PROJECT_LOG).
$RoundList = @($Rounds -split '[ ,;]+' | Where-Object { $_ -ne "" } | ForEach-Object { [int]$_ })
$ErrorActionPreference = "Continue"
Set-Location (Split-Path $PSScriptRoot -Parent)
$py = ".\.venv\Scripts\python.exe"

# BatteryStatus 2 = on mains power. No battery at all (a desktop) is fine too.
$battery = Get-CimInstance Win32_Battery -ErrorAction SilentlyContinue | Select-Object -First 1
if ($battery -and $battery.BatteryStatus -ne 2 -and -not $AllowBattery) {
    "The laptop is on battery. Timings on battery are much slower and cannot be compared."
    "Plug it in, or pass -AllowBattery to run anyway."
    exit 1
}

if (-not $Keep) { Remove-Item -Recurse -Force "results\$Out" -ErrorAction SilentlyContinue }
New-Item -ItemType Directory -Force "results\$Out" | Out-Null
$orderFile = "results\$Out\block_order.csv"
if (-not (Test-Path $orderFile)) { "round,position,strategy,N,started" | Set-Content $orderFile }

"EXP10 START $(Get-Date -Format HH:mm:ss)  rounds: $($RoundList -join ',')  keep: $Keep  replication: $(-not $NoReplication)"
$common = @("scripts\run_benchmark.py", "--dataset", "msmarco", "--backend", "faiss", "--sizes", "100000",
            "--workloads", "uniform", "--repeats", "2", "--queries", "1000", "--tp-repeats", "1",
            "--concurrency", "16", "--no-drift", "--no-pg", "--settle-s", "10", "--shuffle-settings",
            "--out", $Out)
$blocks = @(@("hash", 2), @("hash", 4), @("hash", 8), @("cluster", 2), @("cluster", 4), @("cluster", 8))
$failed = 0
foreach ($round in $RoundList) {
    # numpy seeds every generator through SeedSequence, so consecutive seeds give
    # unrelated permutations (unlike .NET's Random with consecutive seeds).
    $perm = & $py -c "import numpy as np; print(' '.join(map(str, np.random.default_rng($(1000 + $round)).permutation($($blocks.Count)))))"
    $idx = @($perm -split ' ' | ForEach-Object { [int]$_ })
    "=== ROUND $round  order: $(($idx | ForEach-Object { "$($blocks[$_][0])-$($blocks[$_][1])" }) -join ', ')  $(Get-Date -Format HH:mm:ss)"
    $pos = 0
    foreach ($i in $idx) {
        $strategy, $n = $blocks[$i][0], $blocks[$i][1]
        "$round,$pos,$strategy,$n,$(Get-Date -Format s)" | Add-Content $orderFile
        $pos++
        $cmd = $common + @("--nodes", "$n", "--strategies", $strategy,
                            "--rep-offset", "$(2 * $round)", "--router-seed", "$(42 + $round)")
        if ($strategy -eq "hash") {
            $cmd += @("--ef-sweep", "10", "12", "16", "32", "64", "128")
        } else {
            $probes = 1..$n | ForEach-Object { "$_" }
            $cmd += @("--ef-sweep", "16", "32", "64", "128", "--probes") + $probes
            if ($NoReplication) { $cmd += @("--replicate", "0") } else { $cmd += @("--replicate", "0", "0.2") }
        }
        "--- round $round $strategy N=$n $(Get-Date -Format HH:mm:ss)"
        & $py @cmd
        if ($LASTEXITCODE -ne 0) { $failed++; "!!! block failed: round $round $strategy N=$n (exit $LASTEXITCODE)" }
    }
    "=== ROUND $round finished $(Get-Date -Format HH:mm:ss)"
}
"EXP10 MEASUREMENTS DONE $(Get-Date -Format HH:mm:ss)  failed blocks: $failed"
# The analysis was fixed before this experiment ran: docs\EXP10_ANALYSIS_PLAN.md
# (primary = convex hull; the Exp 9 method is reported next to it as a check).
& $py scripts\tradeoff_analysis.py $Out --round-size 2 --primary hull
"EXP10 DONE $(Get-Date -Format HH:mm:ss)"
