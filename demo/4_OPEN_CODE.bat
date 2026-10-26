@echo off
setlocal
cd /d "%~dp0.."
title VecShard - Open source code

where code >nul 2>&1
if errorlevel 1 (
    echo VS Code's command-line launcher was not found.
    echo Opening the project in File Explorer instead.
    start "" "%CD%"
    exit /b 0
)

start "" code "%CD%"

