@echo off
setlocal
REM Clipper launcher for Windows. Double-click to start watching streams.
REM Other commands: start-clipper.bat test / check / auth youtube / auth tiktok
cd /d "%~dp0"

where ffmpeg >nul 2>&1
if errorlevel 1 (
  echo ffmpeg isn't installed. Installing it now with winget...
  winget install --id Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements
  echo.
  echo ffmpeg installed. Close this window and double-click start-clipper.bat again.
  pause
  exit /b 0
)

if exist .venv-clipper\ready goto run
set PY=
for %%V in (3.12 3.13 3.11) do (
  if not defined PY (
    py -%%V -c "import sys" >nul 2>&1 && set PY=py -%%V
  )
)
if not defined PY (
  echo Clipper needs Python 3.12. Install it from https://www.python.org/downloads/release/python-3120/
  pause
  exit /b 1
)
%PY% -m venv .venv-clipper || goto fail
call .venv-clipper\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements-clipper.txt || goto fail
echo ok> .venv-clipper\ready
goto launch

:run
call .venv-clipper\Scripts\activate.bat
pip install -q -r requirements-clipper.txt

:launch
python -m clipper %*
pause
exit /b 0

:fail
echo.
echo Setup failed. Scroll up to see the error, or send a screenshot.
pause
exit /b 1
