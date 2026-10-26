@echo off
setlocal
cd /d "%~dp0.."
title VecShard - Live backend demonstration

if not exist ".venv\Scripts\python.exe" (
    echo ERROR: The project Python environment was not found.
    pause
    exit /b 1
)

set "OUT=demo_backend_%RANDOM%_%RANDOM%"
> "demo\.last_result" echo %OUT%

echo VecShard live backend demonstration
echo ==================================
echo Results folder: results\%OUT%
echo.
echo This starts separate Python shard processes, sends requests over gRPC,
echo searches FAISS HNSW indexes, and stores durable vector copies in PostgreSQL.
echo.
echo While this runs, open Task Manager and look for multiple python.exe processes.
echo Do not close this window until the benchmark finishes.
echo.

".venv\Scripts\python.exe" scripts\run_benchmark.py --quick --out "%OUT%"
if errorlevel 1 (
    echo.
    echo The demonstration did not finish successfully.
    echo Make sure you ran 1_START_DATABASE.bat first.
    pause
    exit /b 1
)

echo.
echo Demonstration complete. Opening the results folder...
start "" "results\%OUT%"
pause

