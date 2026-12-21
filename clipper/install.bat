@echo off
rem One-click setup for the Kick auto-clipper on Windows.
rem Downloads the clipper, installs Python if needed, starts it, and makes it
rem start by itself at login. Run it again any time to update.
rem To stop it starting at login, delete "Kick Clipper.lnk" from the Startup
rem folder (press Win+R and type shell:startup).
setlocal
title Kick Clipper setup
set "APP=%LOCALAPPDATA%\KickClipper"
set "WORK=%TEMP%\kickclipper-%RANDOM%%RANDOM%"
set "URL=https://github.com/dpani13/dpani13/archive/refs/heads/claude/sharp-mendel-wmbm59.zip"
echo Downloading the clipper...
mkdir "%WORK%"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; [Net.ServicePointManager]::SecurityProtocol='Tls12'; Invoke-WebRequest -UseBasicParsing $env:URL -OutFile (Join-Path $env:WORK 'c.zip'); Expand-Archive (Join-Path $env:WORK 'c.zip') (Join-Path $env:WORK 'x'); $src=(Get-ChildItem (Join-Path $env:WORK 'x') -Directory | Select-Object -First 1).FullName; New-Item -ItemType Directory -Force $env:APP | Out-Null; Copy-Item (Join-Path $src 'clipper\*') $env:APP -Recurse -Force"
if errorlevel 1 goto failed
rmdir /s /q "%WORK%"
echo Setting it to start when you log in...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $w=New-Object -ComObject WScript.Shell; $s=$w.CreateShortcut((Join-Path $w.SpecialFolders.Item('Startup') 'Kick Clipper.lnk')); $s.TargetPath=(Join-Path $env:APP 'start.bat'); $s.WorkingDirectory=$env:APP; $s.WindowStyle=7; $s.Save()"
if errorlevel 1 echo Could not set that up. The clipper still works, but you will have to start it yourself.
start "Kick Clipper" /d "%APP%" cmd /c start.bat
echo Done. The clipper is starting in its own window. Leave that window open.
echo Clips will be saved in %APP%\clips
pause
exit /b 0

:failed
echo Download failed. Check your internet connection and run this again.
pause
exit /b 1
