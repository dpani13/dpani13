@echo off
setlocal
REM Worldloop launcher for Windows. First run installs everything (several GB).
cd /d "%~dp0"

if "%1"=="demo" goto light
if "%1"=="cloud" goto light

REM A finished, GPU-ready install leaves this marker. Without it we (re)build the environment.
if exist .venv\worldloop-ready goto run

REM PyTorch's GPU builds only exist for certain Python versions, so pick one of those.
set PY=
for %%V in (3.12 3.13 3.11) do (
  if not defined PY (
    py -%%V -c "import sys" >nul 2>&1 && set PY=py -%%V
  )
)
if not defined PY (
  echo.
  echo Worldloop needs Python 3.12 ^(newer versions like 3.15 don't have GPU PyTorch yet^).
  echo Install it from https://www.python.org/downloads/release/python-3120/
  echo You can keep your other Python installed. Then run start.bat again.
  pause
  exit /b 1
)
echo Using %PY%

if exist .venv (
  echo Removing the old environment...
  rmdir /s /q .venv
)
%PY% -m venv .venv || goto fail
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip

echo Installing PyTorch with NVIDIA GPU support...
pip install torch --index-url https://download.pytorch.org/whl/cu128 || goto fail
pip install -r requirements-gpu.txt || goto fail

python -c "import torch,sys; ok=torch.cuda.is_available(); print('GPU:', torch.cuda.get_device_name(0) if ok else 'NOT FOUND'); sys.exit(0 if ok else 1)"
if errorlevel 1 (
  echo.
  echo PyTorch can't see your NVIDIA graphics card. Update your NVIDIA driver from
  echo https://www.nvidia.com/Download/index.aspx then run start.bat again.
  echo To try the interface anyway, run: start.bat demo
  pause
  exit /b 1
)
echo ok> .venv\worldloop-ready
goto launch

:run
call .venv\Scripts\activate.bat
REM Pick up any packages added since the last run (quick when nothing changed).
pip install -q -r requirements-gpu.txt

:launch
start "" http://localhost:8001
python -m uvicorn app.server:app --host 127.0.0.1 --port 8001
pause
exit /b 0

:light
REM "demo" is free placeholders; "cloud" is the paid fal.ai service. Neither needs a graphics card.
if "%1"=="demo" set WORLDLOOP_DEMO=1
if "%1"=="cloud" set WORLDLOOP_ENGINE=cloud
if not exist .venv-light py -3 -m venv .venv-light || goto fail
call .venv-light\Scripts\activate.bat
pip install -q -r requirements.txt || goto fail
goto launch

:fail
echo.
echo Setup failed. Scroll up to see the error, or send a screenshot.
pause
exit /b 1
