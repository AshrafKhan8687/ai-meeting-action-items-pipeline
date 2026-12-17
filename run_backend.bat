@echo off
REM Windows shortcut: double-click karo. Pehli dafa venv banata hai + packages install karta hai.
cd /d "%~dp0backend"
if not exist .venv (
  echo Creating virtual environment...
  py -m venv .venv 2>nul || python -m venv .venv
)
.venv\Scripts\python -m pip install -q -r requirements.txt
echo.
echo Backend: http://127.0.0.1:8000   (docs: http://127.0.0.1:8000/docs)
echo Ab frontend\index.html ko Live Server se kholo.
echo.
.venv\Scripts\python -m uvicorn main:app --reload --port 8000
pause
