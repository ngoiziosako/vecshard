@echo off
setlocal
cd /d "%~dp0.."
title VecShard - Stop PostgreSQL

echo Stopping the private VecShard PostgreSQL server...
echo.
".venv\Scripts\python.exe" scripts\pg.py stop
echo.
echo The VecShard database server is stopped. The stored data remains on disk.
pause

