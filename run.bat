@echo off
rem stockpick-rag: start auth server (8001), API (8000) and UI (8501) in three windows
cd /d %~dp0
rem UTF-8 mode: pip reads requirements.txt (Korean comments) without cp949 errors
set PYTHONUTF8=1
if not exist .venv\Scripts\python.exe (
  echo [setup] creating .venv ...
  py -3.11 -m venv .venv
  .venv\Scripts\python -m pip install -r requirements.txt
)
if not exist eval\report.json .venv\Scripts\python -m eval.run_eval
start "stockpick-rag AUTH" cmd /k ".venv\Scripts\python -m uvicorn app.aserver:app --port 8001"
start "stockpick-rag API" cmd /k ".venv\Scripts\python -m uvicorn app.main:app --port 8000"
timeout /t 3 >nul
start "stockpick-rag UI" cmd /k ".venv\Scripts\python -m streamlit run ui\app.py --server.port 8501"
timeout /t 4 >nul
start http://localhost:8501
