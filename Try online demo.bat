@echo off
setlocal
cd /d "%~dp0Pet247Online"
title Pet247 online demo
where node >nul 2>&1
if errorlevel 1 goto nonode
for /f %%v in ('node -p "process.versions.node.split('.')[0]"') do set NODE_MAJOR=%%v
if %NODE_MAJOR% LSS 22 goto oldnode
if not exist node_modules (
  echo First start: installing the local demo packages. This needs the internet.
  call npm ci
  if errorlevel 1 goto failed
)
start "Pet247 online server" cmd /k "cd /d "%~dp0Pet247Online" && npm start"
timeout /t 3 /nobreak >nul
start "" "http://localhost:8300"
echo The online demo should now be open. Close the Pet247 online server window to stop it.
timeout /t 8
exit /b 0
:nonode
echo Node.js 22 or newer is required. Install it from https://nodejs.org/ and try again.
pause
exit /b 1
:oldnode
echo Node.js 22 or newer is required. Your current Node.js is too old.
pause
exit /b 1
:failed
echo The demo package installation did not finish. Check the internet and try again.
pause
exit /b 1
