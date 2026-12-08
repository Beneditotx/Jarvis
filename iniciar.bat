@echo off
cd /d "%~dp0"
title JARVIS
set "OL=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
"%OL%" list >nul 2>&1 || start "" /min "%OL%" serve
timeout /t 2 /nobreak >nul
venv\Scripts\python.exe jarvis.py %*
pause
