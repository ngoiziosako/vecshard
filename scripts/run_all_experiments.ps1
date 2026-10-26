# Runs experiments 2-5 one after another (about 2-3 hours), then the report.
# Waits for experiment 1 (the reruns) to finish first.
# Progress: results\run_all_experiments.log
$ErrorActionPreference = "Continue"
Set-Location (Split-Path $PSScriptRoot -Parent)
$py = ".\.venv\Scripts\python.exe"
while (-not (Select-String -Path results\exp1_rerun.log -Pattern "EXP1 DONE" -Quiet -ErrorAction SilentlyContinue)) {
    Start-Sleep 30
}
"START $(Get-Date -Format HH:mm:ss)"
foreach ($e in "exp2_network_delay", "exp3_eight_shards", "exp4_adaptive_probing", "exp5_recluster") {
    "=== $e $(Get-Date -Format HH:mm:ss)"
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File "scripts\$e.ps1" *>&1 | Tee-Object -FilePath "results\$e.log"
}
& $py scripts\report_experiments.py
"ALL DONE $(Get-Date -Format HH:mm:ss)"
