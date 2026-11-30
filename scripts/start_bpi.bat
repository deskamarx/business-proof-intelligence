@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0\.."
set "PYTHONIOENCODING=utf-8"
set "PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True"
set "PADDLE_PDX_CACHE_HOME=%CD%\models\paddlex"
set "TESSDATA_PREFIX=%CD%\tools\tesseract\tessdata"
set "PYTHONPATH=%CD%\backend"
if not exist ".venv\Scripts\python.exe" (
    echo ERROR: .venv not found. Run scripts\install_bpi.ps1 first.
    pause
    exit /b 1
)
if "%BPI_DISABLE_WORKER%"=="" set "BPI_DISABLE_WORKER=0"
start "BPI Server" /min cmd /c ".venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8730 >> logs\server.log 2>&1"
timeout /t 4 /nobreak >nul
start "" http://127.0.0.1:8730
echo BPI started at http://127.0.0.1:8730
exit /b 0