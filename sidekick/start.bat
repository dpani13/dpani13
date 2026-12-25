@echo off
setlocal
REM Sidekick launcher for Windows. The first run installs what it needs (a few minutes).
REM   start.bat           the bar, with voice
REM   start.bat check     test the screen, mouse, microphone and API key
REM   start.bat novoice   typed requests only
cd /d "%~dp0"

if exist .venv\sidekick-ready goto run

set PY=
for %%V in (3.13 3.12 3.11 3.10) do (
  if not defined PY (
    py -%%V -c "import sys" >nul 2>&1 && set PY=py -%%V
  )
)
if not defined PY (
  echo.
  echo Sidekick needs Python 3.10 to 3.13. Install 3.12 from
  echo https://www.python.org/downloads/release/python-3120/ then run start.bat again.
  pause
  exit /b 1
)
echo Using %PY%
if exist .venv rmdir /s /q .venv
%PY% -m venv .venv || goto fail
call .venv\Scripts\activate.bat
python -m pip install -q --upgrade pip
pip install -r requirements-core.txt || goto fail
pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo The voice packages didn't install, so Sidekick will take typed requests only.
)
echo ok> .venv\sidekick-ready

:run
call .venv\Scripts\activate.bat
if not exist .env (
  copy .env.example .env >nul
  echo.
  echo Paste your Claude API key into the .env file that just opened, save it, then run start.bat again.
  notepad .env
  exit /b 0
)
if "%1"=="check" (
  python -m app.main --check
  pause
  exit /b 0
)
if "%1"=="novoice" (
  python -m app.main --no-voice
) else (
  python -m app.main
)
if errorlevel 1 pause
exit /b 0

:fail
echo.
echo Setup failed. Scroll up to see the error.
pause
exit /b 1
