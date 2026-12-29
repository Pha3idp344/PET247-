@echo off
cd /d "%~dp0"
set "PET247=%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$f=$env:PET247; $s=(New-Object -ComObject WScript.Shell).CreateShortcut([IO.Path]::Combine([Environment]::GetFolderPath('Desktop'),'Pet247.lnk')); $s.TargetPath=$f+'Start Pet247.bat'; $s.WorkingDirectory=$f; $s.IconLocation=$f+'web\img\pet247.ico'; $s.WindowStyle=7; $s.Save()"
if errorlevel 1 (echo The icon could not be made.) else (echo Pet247 is now on your desktop.)
pause
