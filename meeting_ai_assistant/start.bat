@echo off
rem Meeting AI Assistant - start
cd /d %~dp0
if not exist .venv (
  echo [NG] Run setup.bat first.
  pause
  exit /b 1
)
call .venv\Scripts\activate.bat
streamlit run app.py --server.address 127.0.0.1 --browser.gatherUsageStats false
pause
