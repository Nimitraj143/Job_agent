@echo off
cd /d "%~dp0"
echo ===== Step 1: checking Python =====
python --version || (echo Python not found. Install from python.org & pause & exit /b)
echo.
echo ===== Installing tools (1-3 minutes, please wait) =====
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
echo.
echo ===== Making a fake test file =====
.venv\Scripts\python make_sample.py
echo.
echo ===== Running the agent in test mode =====
echo When it asks, type  a  and press Enter.
.venv\Scripts\python main.py --excel sample.xlsx --offline
echo.
echo ===== If you saw a fake email above, it WORKED. =====
pause
