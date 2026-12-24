@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run run.cmd once to install dependencies first.
  exit /b 1
)
.venv\Scripts\python.exe -m unittest discover -s tests -v
