@echo off
cd /d "%~dp0"
echo Connecting Google Drive (one time)...
.venv\Scripts\python.exe drive_upload.py --setup
echo.
pause
