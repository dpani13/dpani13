@echo off
setlocal
REM Sidekick launcher for Windows. The first run installs what it needs.
cd /d "%~dp0"
if not exist .venv py -3 -m venv .venv || goto fail
call .venv\Scripts\activate.bat
pip install -q -r requirements.txt || goto fail
start "" http://localhost:8002
python -m uvicorn app.server:app --host 127.0.0.1 --port 8002
pause
exit /b 0

:fail
echo.
echo Setup failed. Sidekick needs Python 3.11 or newer from https://www.python.org/downloads/
echo Scroll up to see the error, or send a screenshot.
pause
exit /b 1
