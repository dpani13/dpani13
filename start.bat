@echo off
REM Driftcam launcher for Windows. First run installs everything (several GB).
cd /d "%~dp0"
if not exist .venv (
  echo Creating Python environment...
  python -m venv .venv || (echo Python 3.10+ is required: https://www.python.org/downloads/ & pause & exit /b 1)
  call .venv\Scripts\activate.bat
  python -m pip install --upgrade pip
  echo Installing PyTorch with NVIDIA GPU support...
  pip install torch --index-url https://download.pytorch.org/whl/cu128
  pip install -r requirements.txt
) else (
  call .venv\Scripts\activate.bat
)
if "%1"=="demo" set DRIFTCAM_DEMO=1
start "" http://localhost:8000
python -m uvicorn app.server:app --host 127.0.0.1 --port 8000
pause
