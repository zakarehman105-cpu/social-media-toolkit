#!/bin/bash
cd "$(dirname "$0")"
command -v ffmpeg >/dev/null || echo "WARNING: FFmpeg install karo (brew install ffmpeg / sudo apt install ffmpeg)"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt
echo "MediaKit: http://127.0.0.1:8000"
.venv/bin/uvicorn backend.app:app --host 127.0.0.1 --port 8000
