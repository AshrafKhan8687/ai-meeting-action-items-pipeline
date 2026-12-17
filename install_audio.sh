#!/usr/bin/env bash
# OPTIONAL: audio record/upload (Whisper) ke liye. Sirf ek dafa chalao.
cd "$(dirname "$0")/backend"
[ -d .venv ] || python3 -m venv .venv
if .venv/bin/python -m pip install -r requirements-audio.txt; then
  echo "Done. Ab ./run_backend.sh dobara chalao."
else
  echo "[!] faster-whisper install nahi ho saka (aksar naye Python version ki wajah se)."
  echo "    Hal 1: Python 3.11/3.12 se venv banao.  Hal 2: OPENAI_API_KEY set karo."
  echo "    Baaqi sab features iske baghair bhi chalte hain."
fi
