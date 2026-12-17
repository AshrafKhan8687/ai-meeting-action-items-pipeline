#!/usr/bin/env bash
# macOS/Linux shortcut. Pehli dafa venv banata hai + packages install karta hai.
set -e
cd "$(dirname "$0")/backend"
if [ ! -d .venv ]; then
  echo "Creating virtual environment..."
  python3 -m venv .venv
fi
.venv/bin/python -m pip install -q -r requirements.txt
echo
echo "Backend: http://127.0.0.1:8000   (docs: http://127.0.0.1:8000/docs)"
echo "Ab frontend/index.html ko Live Server se kholo."
echo
exec .venv/bin/python -m uvicorn main:app --reload --port 8000
