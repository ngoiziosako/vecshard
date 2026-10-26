@echo off
setlocal
cd /d "%~dp0.."
title VecShard - Start PostgreSQL

if not exist ".venv\Scripts\python.exe" (
    echo ERROR: The project Python environment was not found.
    echo Expected: %CD%\.venv\Scripts\python.exe
    pause
    exit /b 1
)

echo Starting the private VecShard PostgreSQL server on localhost:5440...
echo.
".venv\Scripts\python.exe" scripts\pg.py start
if errorlevel 1 (
    echo.
    echo PostgreSQL did not start. Keep this window open and ask for help with the message above.
    pause
    exit /b 1
)

echo.
echo PostgreSQL is ready. You may now open pgAdmin and connect to port 5440.
pause

