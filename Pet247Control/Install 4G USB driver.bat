@echo off
setlocal
cd /d "%~dp0"
title Pet247 - Install 4G USB driver
if not exist "drivers\unisoc-4g\sprdvcom.inf" (
  echo The UNISOC driver is missing. Restore the drivers folder from the Pet247 ZIP.
  pause
  exit /b 1
)
net session >nul 2>&1
if not errorlevel 1 goto install
echo Windows will ask for permission to install the supplied tracker driver.
powershell -NoProfile -Command "Start-Process cmd -ArgumentList '/c \"\"%~f0\"\"' -Verb RunAs"
exit /b
:install
echo Installing the signed UNISOC / Spreadtrum USB serial driver...
pnputil /add-driver "%~dp0drivers\unisoc-4g\sprdvcom.inf" /install
if errorlevel 1 goto failed
echo.
echo Driver installed. Unplug the tracker, wait 10 seconds, and plug it in again.
echo Then open Pet247, choose Connect, then USB cable, then Read by cable.
pause
exit /b 0
:failed
echo.
echo Windows did not install the driver. Open Device Manager and check the tracker,
echo or use the full supplied pack in device_tools\DriversForWin10.
pause
exit /b 1
