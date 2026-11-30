@echo off
cd /d "%~dp0\.."
call scripts\stop_bpi.bat
call scripts\backup_bpi.bat
cd frontend
call npm ci
call npm run build
cd ..
echo Update complete. Run scripts\start_bpi.bat
pause