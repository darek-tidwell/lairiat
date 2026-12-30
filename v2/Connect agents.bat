@echo off
rem Connects the agents on this computer to Lairiat. It asks before each change.
setlocal
where py >nul 2>nul && (py -3 "%~dp0." setup & goto done)
where python >nul 2>nul && (python "%~dp0." setup & goto done)
echo Lairiat needs Python 3.10 or newer: https://www.python.org/downloads/
:done
if errorlevel 1 echo Something was not connected. The lines above say why.
pause
