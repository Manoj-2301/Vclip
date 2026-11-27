@echo off
cd /d "%~dp0"

if not exist ".venv" (
    echo Creating virtual environment...
    python -m venv .venv
)

echo Activating environment and checking requirements...
call .venv\Scripts\activate
python -m pip install -r requirements.txt --quiet

echo.
echo Make sure ffmpeg and ffprobe are installed and available on PATH.
echo Starting local dashboard at http://127.0.0.1:5000
echo (Keep this window open while using the dashboard. Press Ctrl+C to stop.)
echo.
python app.py
pause
