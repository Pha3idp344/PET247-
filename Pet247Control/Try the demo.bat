@echo off
cd /d "%~dp0"
title Pet247 DEMO
.venv\Scripts\python -c "import aiohttp, bleak, serial" >nul 2>&1
if not errorlevel 1 goto run
echo First start: installing. This needs the internet and takes about a minute.
if exist .venv rmdir /s /q .venv
py -3 -m venv .venv >nul 2>&1 || python -m venv .venv >nul 2>&1
if not exist .venv\Scripts\python.exe goto nopython
.venv\Scripts\python -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto failed
:run
.venv\Scripts\python -m pet247.main --demo %*
pause
exit /b
:nopython
echo Python is missing. Install Python 3.11 or newer from https://www.python.org/downloads/ and start this again.
pause
exit /b 1
:failed
echo The installation did not finish. Check the internet connection and start this again.
pause
exit /b 1
