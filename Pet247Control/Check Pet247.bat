@echo off
cd /d "%~dp0"
title Pet247 - System check
if not exist .venv\Scripts\python.exe (
  echo Pet247 is not installed yet. Run Start Pet247 once first.
  pause
  exit /b 1
)
.venv\Scripts\python -m pet247.checkup
echo.
pause
