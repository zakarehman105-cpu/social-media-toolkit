@echo off
title MediaKit (local)
cd /d %~dp0
where python >nul 2>nul || (echo Python nahi mila. https://www.python.org/downloads/ se install karo, "Add to PATH" tick karna. & pause & exit /b)
where ffmpeg >nul 2>nul || echo WARNING: FFmpeg nahi mila. https://www.gyan.dev/ffmpeg/builds/ se install karke PATH mein add karo.
if not exist .venv (python -m venv .venv)
.venv\Scripts\pip install -q -r requirements.txt
echo MediaKit chal raha hai: http://127.0.0.1:8000
start http://127.0.0.1:8000
.venv\Scripts\uvicorn backend.app:app --host 127.0.0.1 --port 8000
pause
