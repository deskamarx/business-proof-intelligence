@echo off
cd /d "%~dp0\.."
set "PYTHONPATH=%CD%\backend"
set "PYTHONIOENCODING=utf-8"
echo Usage: restore_bpi.bat backup_name.sqlite3
.venv\Scripts\python.exe -c "from app.services.backup import restore_backup; import sys; print(restore_backup(sys.argv[1], 'RESTORE'))" %1
pause