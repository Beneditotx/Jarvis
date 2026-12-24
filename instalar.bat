@echo off
setlocal
set PIP_DEFAULT_TIMEOUT=120
set PIP_RETRIES=15
cd /d "%~dp0"
title Instalando o Jarvis
set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not exist "%PY%" (
  echo [1/5] Instalando Python 3.12...
  winget install -e --id Python.Python.3.12 --scope user --accept-source-agreements --accept-package-agreements
)
if not exist "%PY%" for /f "delims=" %%i in ('py -3.12 -c "import sys;print(sys.executable)" 2^>nul') do set "PY=%%i"
if not exist "%PY%" goto erro
set "OL=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
if not exist "%OL%" (
  echo [2/5] Instalando Ollama...
  winget install -e --id Ollama.Ollama --accept-source-agreements --accept-package-agreements
)
if not exist "%OL%" goto erro
echo [3/5] Instalando bibliotecas, baixa mais de 1 GB...
if not exist venv\Scripts\python.exe "%PY%" -m venv venv
if errorlevel 1 goto erro
venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto erro
rem gestos: sem as dependencias opcionais (segunda copia do OpenCV e matplotlib, que o Jarvis nao usa)
venv\Scripts\python.exe -m pip install --no-deps mediapipe==1.4.0 absl-py==2.5.1
if errorlevel 1 goto erro
echo [4/5] Baixando os modelos de voz...
venv\Scripts\python.exe preparar.py
if errorlevel 1 goto erro
echo [5/5] Baixando as IAs locais, cerca de 9 GB...
"%OL%" list >nul 2>&1 || start "" /min "%OL%" serve
timeout /t 5 /nobreak >nul
"%OL%" pull qwen3:4b-instruct
if errorlevel 1 goto erro
rem modelo maior, trocado pelo botao IA LOCAL do HUD; se falhar o Jarvis segue com o de cima
"%OL%" pull qwen3.5:9b || echo Nao deu para baixar o qwen3.5:9b agora. Depois rode: ollama pull qwen3.5:9b
rem Jarvis.exe: so da a partida (iniciador.cs), criado aqui com o compilador do Windows; se falhar, fica o iniciar.bat
if not exist Jarvis.exe "%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /codepage:65001 /target:winexe /platform:x64 /optimize /win32icon:jarvis.ico /r:System.Windows.Forms.dll /out:Jarvis.exe iniciador.cs
echo.
if exist Jarvis.exe (echo PRONTO! Agora abra o Jarvis.exe. Se o antivirus bloquear, use o iniciar.bat) else (echo PRONTO! Agora abra o iniciar.bat)
pause
exit /b 0
:erro
echo.
echo DEU ERRO. Tire um print desta janela e mande para o Claude.
pause
exit /b 1
