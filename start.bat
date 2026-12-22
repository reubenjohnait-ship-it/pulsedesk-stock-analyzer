@echo off
title PulseDesk - Live NSE/BSE Auto-Marked Stock Analyzer
cd /d "%~dp0"
echo Starting PulseDesk server on http://127.0.0.1:8000 ...
start "" "http://127.0.0.1:8000"
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
pause
