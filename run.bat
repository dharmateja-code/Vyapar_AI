@echo off
title VyaparAI - Multilingual MSME Assistant
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Creating Python virtual environment...
    py -m venv .venv
)

echo Installing/checking dependencies...
".venv\Scripts\python.exe" -m pip install -r requirements.txt --quiet

echo.
echo Starting VyaparAI on http://127.0.0.1:8000
echo Press Ctrl+C to stop.
echo.
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
