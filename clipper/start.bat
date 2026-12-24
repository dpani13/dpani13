@echo off
REM Starts the clipper. The first run installs everything and asks for your posting key.
cd /d "%~dp0"
if not exist .venv py -3 -m venv .venv || goto fail
call .venv\Scripts\activate.bat
pip install -q -r requirements.txt || goto fail
if not exist .env python -m autoclip.main setup
python -m autoclip.main run
pause
exit /b 0
:fail
echo Setup failed. Install Python 3.12 from https://www.python.org/downloads/ and try again.
pause
exit /b 1
