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

Write-Host "Installing packages ..."
& $py -m pip install --upgrade pip --quiet
& $py -m pip install -r requirements.txt --quiet

Write-Host "Generating gRPC code ..."
& $py -c "from vecshard import rpc; rpc.load(); print('gRPC stubs ready')"

Write-Host "Running tests ..."
& $py -m unittest discover -s tests -v

Write-Host ""
Write-Host "Setup complete. Next:"
Write-Host "  .\.venv\Scripts\python.exe scripts\run_benchmark.py --quick --no-pg"
Write-Host "  .\.venv\Scripts\python.exe scripts\plot_results.py"
