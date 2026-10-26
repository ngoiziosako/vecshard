@echo off
setlocal
cd /d "%~dp0.."
title VecShard - Start Docker containers

where docker >nul 2>&1
if errorlevel 1 (
    echo Docker was not found. Open Docker Desktop, wait for the engine to start,
    echo and then double-click this file again.
    pause
    exit /b 1
)

docker info >nul 2>&1
if errorlevel 1 (
    echo Docker Desktop is installed, but its engine is not ready.
    echo Open Docker Desktop, wait for Engine running, and try again.
    pause
    exit /b 1
)

echo Generating the four-shard Docker configuration...
".venv\Scripts\python.exe" docker\gen_compose.py --shards 4 --cpus-per-shard 1
if errorlevel 1 goto :failed

echo Building and starting the containers...
docker compose -f docker\docker-compose.yml up -d --build
if errorlevel 1 goto :failed

echo.
docker compose -f docker\docker-compose.yml ps
echo.
echo The containers are running. Open Docker Desktop to view them and their logs.
pause
exit /b 0

:failed
echo.
echo Docker did not start the demonstration successfully.
pause
exit /b 1

