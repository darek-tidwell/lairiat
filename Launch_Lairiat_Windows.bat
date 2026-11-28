@echo off
title Lairiat — Multi-Agent Workspace Hub
cd /d "%~dp0"

set PY_CMD=
where python >nul 2>nul && set PY_CMD=python
if "%PY_CMD%"=="" (
    where py >nul 2>nul && set PY_CMD=py -3
)
if "%PY_CMD%"=="" (
    echo [!] Python 3 is needed to run Lairiat.
    echo Opening the free Python download page...
    start https://www.python.org/downloads/
    pause
    exit /b 1
)

echo Starting Lairiat Hub on http://127.0.0.1:8765 ...
start /b %PY_CMD% lairiat_server.py
timeout /t 2 /nobreak >nul

set URL=http://127.0.0.1:8765

if exist "C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe" (
    start "" "C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe" --app=%URL% --window-size=480,720
) else if exist "C:\Program Files\Google\Chrome\Application\chrome.exe" (
    start "" "C:\Program Files\Google\Chrome\Application\chrome.exe" --app=%URL% --window-size=480,720
) else if exist "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" (
    start "" "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" --app=%URL% --window-size=480,720
) else (
    start "" %URL%
)

echo.
echo Lairiat is running! Keep this window open while using the hub.
echo Press Ctrl+C or close this window to stop Lairiat.
pause >nul
