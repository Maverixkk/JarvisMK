@echo off
cd /d "%~dp0app"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Jarvis isn't set up yet - double-click "Setup Jarvis" first.
  pause
  exit /b
)
start "" ".venv\Scripts\pythonw.exe" "%~dp0app\main.py"
