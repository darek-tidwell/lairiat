@echo off
rem Starts the hub and opens the screen. Close this window to stop it.
setlocal
where py >nul 2>nul && (py -3 "%~dp0." serve --open & goto done)
where python >nul 2>nul && (python "%~dp0." serve --open & goto done)
echo Lairiat needs Python 3.10 or newer: https://www.python.org/downloads/
:done
if errorlevel 1 echo Lairiat stopped with an error. The lines above say why.
pause
