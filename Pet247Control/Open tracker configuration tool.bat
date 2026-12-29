@echo off
setlocal
cd /d "%~dp0"
title Pet247 - Manufacturer tracker configuration
set "TOOL="
for %%f in ("%~dp0device_tools\TrackerConfig\*_v6.9.exe") do set "TOOL=%%f"
if not defined TOOL (
  echo The supplied configuration tool is missing. Restore device_tools from the Pet247 ZIP.
  pause
  exit /b 1
)
echo You do not need this tool: use Connect, USB cable, Change address in Pet247.
echo It seems to save what you type to an online database. Close this window to stop.
pause
echo Close the USB port in Pet247 before opening the same port in this tool.
echo Only change settings you understand. Write down the tracker password and server address first.
echo.
start "Tracker configuration" /D "%~dp0device_tools\TrackerConfig" "%TOOL%"
