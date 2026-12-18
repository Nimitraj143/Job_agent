@echo off
cd /d "%~dp0"
echo Paste your Gemini API key here and press Enter.
echo (Right-click in this window to paste. The key is not saved anywhere.)
set /p GEMINI_API_KEY=Key: 
echo.
.venv\Scripts\python main.py --excel sample.xlsx --limit 1
echo.
pause
