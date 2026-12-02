@echo off
setlocal
if not exist "%~dp0.tmp" mkdir "%~dp0.tmp"
set "TEMP=%~dp0.tmp"
set "TMP=%TEMP%"
if not exist "%~dp0.venv\Scripts\python.exe" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1"
    if errorlevel 1 goto :failed
)
if not exist "%~dp0hand_landmarker.task" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1"
    if errorlevel 1 goto :failed
)
"%~dp0.venv\Scripts\python.exe" -B "%~dp0hand_console_qt.py" %*
if errorlevel 1 goto :failed
exit /b 0

:failed
pause
exit /b 1
