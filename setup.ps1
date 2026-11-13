# One-time setup on Windows (PowerShell). Run from the project folder:
#   powershell -ExecutionPolicy Bypass -File .\setup.ps1
# Creates .venv, installs the core packages, generates the gRPC code and runs the tests.

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path .venv)) {
    Write-Host "Creating virtual environment .venv ..."
    python -m venv .venv
}
$py = ".\.venv\Scripts\python.exe"

# A failing program does not stop a PowerShell script by itself, so check each step.
function Assert-Ok($what) {
    if ($LASTEXITCODE -ne 0) { Write-Host "FAILED: $what (exit code $LASTEXITCODE)"; exit 1 }
}

Write-Host "Installing packages ..."
& $py -m pip install --upgrade pip --quiet
Assert-Ok "upgrading pip"
& $py -m pip install -r requirements.txt --quiet
Assert-Ok "installing the packages in requirements.txt"

Write-Host "Generating gRPC code ..."
& $py -c "from vecshard import rpc; rpc.load(); print('gRPC stubs ready')"
Assert-Ok "generating the gRPC code"

Write-Host "Running tests ..."
& $py -m unittest discover -s tests -v
Assert-Ok "the tests"

Write-Host ""
Write-Host "Setup complete. Next:"
Write-Host "  .\.venv\Scripts\python.exe scripts\run_benchmark.py --quick --no-pg --out quick_check"
Write-Host "  .\.venv\Scripts\python.exe scripts\plot_results.py --out quick_check"
