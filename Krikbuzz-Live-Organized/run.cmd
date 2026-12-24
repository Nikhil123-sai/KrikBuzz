@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  python -m venv .venv || exit /b 1
)
.venv\Scripts\python.exe -m pip install -r requirements.txt || exit /b 1
echo Open http://127.0.0.1:8000
if exist ".env" (
  .venv\Scripts\python.exe -m uvicorn --env-file .env backend.krikbuzz.main:app --host 127.0.0.1 --port 8000
) else (
  .venv\Scripts\python.exe -m uvicorn backend.krikbuzz.main:app --host 127.0.0.1 --port 8000
)
