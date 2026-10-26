@echo off
setlocal
cd /d "%~dp0.."
title VecShard - Open latest results

if not exist "demo\.last_result" (
    echo No double-click demonstration has been run yet.
    echo Opening the main results folder instead.
    start "" "results"
    exit /b 0
)

set /p OUT=<"demo\.last_result"
if not exist "results\%OUT%" (
    echo The latest results folder does not exist yet: results\%OUT%
    echo The benchmark may still be running.
    pause
    exit /b 1
)

start "" "results\%OUT%"

