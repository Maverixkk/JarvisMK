@echo off
setlocal
cd /d "%~dp0app"
title Jarvis setup
echo.
echo  =============================================
echo    Jarvis setup  (about 5-15 minutes, one time)
echo  =============================================
echo.

rem ---- Python 3.12 ----
set "PY="
for /f "delims=" %%P in ('py -3.12 -c "import sys;print(sys.executable)" 2^>nul') do set "PY=%%P"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PY if exist "%ProgramFiles%\Python312\python.exe" set "PY=%ProgramFiles%\Python312\python.exe"
if not defined PY (
  echo Installing Python 3.12...
  winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
  if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
)
if not defined PY (
  echo.
  echo Couldn't install Python 3.12 automatically.
  echo Install it from python.org ^(tick "Add python.exe to PATH"^), then run Setup Jarvis again.
  start "" "https://www.python.org/downloads/release/python-3128/"
  pause & exit /b 1
)
echo Using %PY%
echo [%date% %time%] setup started > install_log.txt

rem ---- Jarvis's own Python environment ----
if not exist .venv\Scripts\python.exe "%PY%" -m venv .venv >> install_log.txt 2>&1
if not exist .venv\Scripts\python.exe (
  echo Couldn't create Jarvis's Python environment - see app\install_log.txt
  pause & exit /b 1
)
echo Installing Jarvis's parts (this is the long bit)...
.venv\Scripts\python.exe -m pip install --upgrade pip >> install_log.txt 2>&1
.venv\Scripts\python.exe -m pip install -r requirements.txt >> install_log.txt 2>&1
if errorlevel 1 (
  echo.
  echo Something failed while installing - see app\install_log.txt
  pause & exit /b 1
)
.venv\Scripts\python.exe -m playwright install chromium >> install_log.txt 2>&1

rem ---- NVIDIA graphics card: faster speech recognition ----
where nvidia-smi >nul 2>nul
if not errorlevel 1 (
  echo NVIDIA graphics card found - adding faster speech recognition...
  .venv\Scripts\python.exe -m pip install nvidia-cublas-cu12 nvidia-cudnn-cu12==9.* >> install_log.txt 2>&1
)
echo RESULT: OK >> install_log.txt

echo Installing Obsidian and setting up Jarvis's memory (Documents\Jarvis Memory)...
.venv\Scripts\python.exe obsidian.py --setup
echo Making a Desktop shortcut...
.venv\Scripts\python.exe -c "import startup; startup.ensure_shortcuts()" >nul 2>nul

rem tidy: hide the program folder so only Start / Setup / Update show
attrib +h "%~dp0app" >nul 2>nul

echo.
echo  Done! Starting Jarvis - his window will ask for your Claude API key.
echo  (The first start also downloads his voice and speech models - give it a few minutes.)
echo.
start "" ".venv\Scripts\pythonw.exe" "%~dp0app\main.py"
timeout /t 10 >nul
