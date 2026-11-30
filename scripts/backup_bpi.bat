@echo off
cd /d "%~dp0\.."
set "PYTHONPATH=%CD%\backend"
set "PYTHONIOENCODING=utf-8"
.venv\Scripts\python.exe -c "from app.services.backup import create_backup; print(create_backup('manual'))"
pause