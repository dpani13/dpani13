@echo off
setlocal
REM Worldloop launcher for Windows. "start.bat demo" is free and needs no account.
cd /d "%~dp0"
if "%1"=="demo" set WORLDLOOP_DEMO=1

if exist .venv\Scripts\activate.bat goto run
py -3 --version >nul 2>&1
if errorlevel 1 (
  echo Worldloop needs Python. Install it from https://www.python.org/downloads/ and run this again.
  pause
  exit /b 1
)
py -3 -m venv .venv || goto fail

:run
call .venv\Scripts\activate.bat
pip install -q -r requirements.txt || goto fail
start "" http://localhost:8001
python -m uvicorn app.server:app --host 127.0.0.1 --port 8001
pause
exit /b 0

:fail
echo.
echo Setup failed. Scroll up to see the error, or send a screenshot.
pause
exit /b 1
