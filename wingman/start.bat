@echo off
REM Starts Wingman. The first run installs everything and asks for your Claude key.
cd /d "%~dp0"
if not exist .venv py -3 -m venv .venv || goto fail
call .venv\Scripts\activate.bat
pip install -q -r requirements.txt || goto fail
python -m wingman.main
pause
exit /b 0
:fail
echo Setup failed. Install Python 3.12 from https://www.python.org/downloads/ and try again.
pause
exit /b 1
