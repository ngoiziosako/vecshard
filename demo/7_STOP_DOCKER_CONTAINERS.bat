@echo off
setlocal
cd /d "%~dp0.."
title VecShard - Stop Docker containers

if not exist "docker\docker-compose.yml" (
    echo No generated VecShard Docker configuration was found.
    pause
    exit /b 0
)

echo Stopping the VecShard Docker containers...
docker compose -f docker\docker-compose.yml down
echo.
echo The containers are stopped. Saved project files and experiment results remain.
pause

