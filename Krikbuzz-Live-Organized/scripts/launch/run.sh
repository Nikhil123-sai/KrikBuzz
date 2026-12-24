#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
echo "Open http://127.0.0.1:8000"
if [ -f .env ]; then
  exec .venv/bin/python -m uvicorn --env-file .env backend.krikbuzz.main:app --host 127.0.0.1 --port 8000
else
  exec .venv/bin/python -m uvicorn backend.krikbuzz.main:app --host 127.0.0.1 --port 8000
fi
