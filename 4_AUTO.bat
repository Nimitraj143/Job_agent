@echo off
cd /d "%~dp0"
echo Folder: %cd%
echo.
if not exist ".venv\Scripts\python.exe" (
  echo ERROR: .venv folder not found. Put this file in the same folder as 1_TEST_ME.bat.
  goto end
)
if not exist "auto_agent.py" (
  echo ERROR: auto_agent.py not found in this folder. Copy it here and check the file name.
  goto end
)
if not exist "resume_tailor.py" (
  echo ERROR: resume_tailor.py not found in this folder. Copy it here.
  goto end
)
if not exist "resume_data.json" (
  echo ERROR: resume_data.json not found in this folder. Copy it here.
  goto end
)
if not exist "drive_upload.py" (
  echo ERROR: drive_upload.py not found in this folder. Copy it here.
  goto end
)
if not exist "profile.yaml" (
  echo ERROR: profile.yaml not found in this folder.
  goto end
)
.venv\Scripts\python.exe -c "import reportlab" >nul 2>&1
if errorlevel 1 (
  echo Installing resume tool for the first time, please wait...
  .venv\Scripts\python.exe -m pip install reportlab
  echo.
)
if not exist "credentials.json" echo NOTE: Google Drive is not connected yet, so resumes will not be uploaded. Run 5_DRIVE_SETUP.bat after the setup steps.
.venv\Scripts\python.exe auto_agent.py --count 5
:end
echo.
echo ===== Read the messages above. Press any key to close. =====
pause
