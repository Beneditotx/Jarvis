@echo off
cd /d "%~dp0"
title JARVIS
set "OL=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
"%OL%" list >nul 2>&1 || start "" /min "%OL%" serve
timeout /t 2 /nobreak >nul
rem Jarvis.exe: cópia intacta do python.exe (a assinatura continua valendo), para o Gerenciador de Tarefas mostrar "Jarvis".
rem Leva as DLLs junto; o pyvenv.cfg da pasta de cima liga ao venv. Sem ele, roda pelo python do venv.
if not exist venv\Scripts\Jarvis.exe venv\Scripts\python.exe -c "import os,shutil,sys;b=sys.base_prefix;d=os.path.join('venv','Scripts');[shutil.copy2(os.path.join(b,f),d) for f in ('python3.dll','python'+''.join(map(str,sys.version_info[:2]))+'.dll','vcruntime140.dll','vcruntime140_1.dll') if os.path.exists(os.path.join(b,f))];shutil.copy2(os.path.join(b,'python.exe'),os.path.join(d,'Jarvis.exe'))"
if exist venv\Scripts\Jarvis.exe (venv\Scripts\Jarvis.exe jarvis.py %*) else (venv\Scripts\python.exe jarvis.py %*)
pause
