@echo off
REM OPTIONAL: audio record/upload (Whisper) ke liye. Sirf ek dafa chalao.
cd /d "%~dp0backend"
if not exist .venv (
  echo Creating virtual environment...
  py -m venv .venv 2>nul || python -m venv .venv
)
.venv\Scripts\python -m pip install -r requirements-audio.txt
if errorlevel 1 (
  echo.
  echo [!] faster-whisper install nahi ho saka ^(aksar naye Python version ki wajah se^).
  echo     Hal 1: Python 3.11 ya 3.12 se venv banao:  py -3.12 -m venv .venv
  echo     Hal 2: OPENAI_API_KEY set karo — phir OpenAI Whisper use hoga.
  echo     Baaqi sab features ^(paste / live mic / file upload^) iske baghair bhi chalte hain.
) else (
  echo.
  echo Done. Ab run_backend.bat dobara chalao.
)
pause
