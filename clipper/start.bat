@echo off
rem Kick auto-clipper launcher for Windows. First run installs everything.
rem   start.bat          watch the channels in config.json
rem   start.bat test     2-minute self-test with a fake stream
rem   start.bat youtube  connect your YouTube channel (one time)
rem   start.bat instagram connect your Instagram account (one time)
rem   start.bat tiktok   connect your TikTok account (one time)
rem   start.bat review   look at new clips and choose which to post
cd /d "%~dp0"
if exist .venv goto update

set PY=
py -3.12 -c "import sys" >nul 2>&1 && set "PY=py -3.12" && goto found
py -3.13 -c "import sys" >nul 2>&1 && set "PY=py -3.13" && goto found
py -3.11 -c "import sys" >nul 2>&1 && set "PY=py -3.11" && goto found
py -3 -c "import sys" >nul 2>&1 && set "PY=py -3" && goto found
python -c "import sys" >nul 2>&1 && set "PY=python" && goto found
echo Python not found. Installing it...
winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
set "PY="%LOCALAPPDATA%\Programs\Python\Python312\python.exe""
%PY% -c "import sys" >nul 2>&1 && goto found
echo Could not install Python automatically. Install Python 3.12 from https://www.python.org/downloads/
echo and tick "Add python.exe to PATH" during setup.
pause
exit /b 1

:found
echo Setting up for the first time (a few minutes)...
%PY% -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
if errorlevel 1 (
  echo Install failed. Check your internet connection and try again.
  rmdir /s /q .venv
  pause
  exit /b 1
)
echo Installing the free caption tool (optional)...
pip install faster-whisper
if errorlevel 1 echo Captions unavailable; clips will be made without them.
goto run

:update
call .venv\Scripts\activate.bat
pip install -q -r requirements.txt

:run
if /I "%~1"=="test" ( python run.py --test & goto end )
if /I "%~1"=="youtube" ( python run.py --youtube & goto end )
if /I "%~1"=="instagram" ( python run.py --instagram & goto end )
if /I "%~1"=="tiktok" ( python run.py --tiktok & goto end )
if /I "%~1"=="review" ( python run.py --review & goto end )
python run.py
:end
pause
